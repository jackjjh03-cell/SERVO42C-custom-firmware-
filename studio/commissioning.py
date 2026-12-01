"""Verified configuration transactions using the selected EN mode."""
import time
from . import protocol as p, visuals
from .client import DeviceRejected

SETUP_COMMANDS={p.SET_CONFIG,p.SET_PID,p.SET_MOTION,p.SET_DRIVE,p.SET_LIMITS,p.SELECT_MODE,p.ACK,p.CONFIRM_REFERENCE,p.TEACH_BEGIN}
def prepare(client, recover=True):
    status=client.status();run=client.run_status()
    if status["state"]==2 or run["flags"]&17:
        raise ValueError("Stop motor output and finish teaching before editing settings.")
    if not run["flags"]&p.RUN_HOLD_SUPPORTED:
        if run["flags"]&2:raise ValueError("This firmware requires physical EN inactive. Flash matching MOTOR firmware.")
    elif not run["flags"]&p.RUN_SOFTWARE_HOLD:
        client.write(p.SET_ENABLE_HOLD,1)
    # The firmware's separate position tick must observe the new input state.
    for _ in range(12):
        time.sleep(.025);status=client.status();run=client.run_status()
        if not run["flags"]&3 and not run["pending_fault"]:break
    if run["flags"]&3:raise ValueError("Controller did not confirm inhibited output/EN. No settings written.")
    if run["pending_fault"]:raise ValueError("Pending hardware fault. Copy full report.")
    if recover and status["faults"]&48 and run["flags"]&4:
        # Only acknowledge a recovered electrical fault, never an active fault.
        # Firmware enforces independent healthy dwell; rejected ACK is harmless.
        # The firmware requires continuous healthy dwell after inhibiting EN.
        # Observe actual controller time rather than assuming a host delay
        # guarantees fresh samples. Never acknowledge a still-observed fault.
        dwell=client.read(p.GET_CONFIG)[5]
        if dwell<=5000:
            deadline=time.monotonic()+dwell/1000+0.3
            while time.monotonic()<deadline:
                status=client.status();run=client.run_status()
                if status['observed']&~8 or not run['flags']&4 or run['pending_fault']:break
                time.sleep(.05)
            if not status['observed']&~8 and run['flags']&4 and not run['pending_fault']:
                try:client.write(p.ACK)
                except DeviceRejected:pass
        status=client.status();run=client.run_status()
    return status,run

def configure(client,opcode,*values):
    status,run=prepare(client,recover=opcode!=p.ACK)
    if opcode!=p.ACK and status["faults"]&~72:
        raise ValueError("Hardware fault {} remains. Copy full report; settings not changed.".format(status["faults"]))
    client.write(opcode,*values)
    return client.status(),client.run_status()

def save(client):
    status,run=prepare(client)
    reasons=visuals.storage_blockers(status,run)
    if reasons:raise ValueError("Settings not saved: "+" ".join(reasons))
    try:client.write(p.SAVE_SETTINGS)
    except DeviceRejected as exc:
        try:stage,address,expected,actual,ifr,slock,ctrl=client.read(p.GET_FLASH_FAILURE)
        except DeviceRejected:raise exc
        names={0:"No detail",1:"Flash timing setup",2:"Flash permission or busy",3:"Operation mode",4:"Busy timeout",5:"Return to read mode",6:"Erase verification",7:"Not erased",8:"Program verification",9:"Safety preflight (bitmask)",10:"Settings record validation/readback"}
        raise ValueError("Save failed: {} (stage {}), address 0x{:08X}, expected 0x{:X}, actual 0x{:X}, IFR 0x{:X}, SLOCK 0x{:X}, CTRL 0x{:X}".format(names.get(stage,"Unknown"),stage,address,expected,actual,ifr,slock,ctrl)) from exc
    loaded,_,generation=client.read(p.GET_STORAGE)
    if not loaded:raise ValueError("Save not verified; inspect controller.")
    return generation

def prepare_lut(client,expected_drive,cancelled=lambda:False):
    # The table must belong to the same motor configuration that was used
    # for the sweep. Save RAM settings before any LUT journal/erase command.
    if cancelled():raise ValueError('Programming cancelled; calibration table unchanged.')
    status,run=prepare(client)
    reasons=visuals.storage_blockers(status,run,program=True)
    if reasons:raise ValueError(' '.join(reasons))
    if client.read(p.LUT_STATUS)[1]:raise ValueError('Abort the existing transfer before restarting.')
    if expected_drive is None or tuple(client.read(p.GET_DRIVE))!=tuple(expected_drive):
        raise ValueError('Drive configuration changed since sweep. Run a new calibration before programming.')
    if cancelled():raise ValueError('Programming cancelled; calibration table unchanged.')
    try:generation=save(client)
    except DeviceRejected as exc:raise ValueError('Configuration flash save rejected: '+str(exc)+'. Sweep retained; calibration table not written.') from exc
    return generation

def release(client):
    run=client.run_status()
    if run["flags"]&p.RUN_SOFTWARE_HOLD:client.write(p.SET_ENABLE_HOLD,0)
    # SET_ENABLE_HOLD acknowledgement precedes the next position sample.
    # Wait for effective permission, without sending ARM or motion.
    for _ in range(12):
        time.sleep(.025)
        run=client.run_status()
        if run["flags"]&3==2 and not run["flags"]&p.RUN_SOFTWARE_HOLD:
            return run
    if run["flags"]&p.RUN_HOLD_SUPPORTED and not run["flags"]&1:
        client.write(p.SET_ENABLE_HOLD,1)
    raise ValueError("Selected EN mode does not permit motion. Check L/H/Hold and the input state; output remains off.")

def sweep_checks(checks,run):
    # Effective EN is intentionally held while setting up. This is the sole
    # actionable readiness exception; start always rechecks after release.
    return [(name,ok or (name=="External enable" and bool(run["flags"]&p.RUN_SOFTWARE_HOLD)),
             why) for name,ok,why in checks]


def begin_sweep(client,current,cancelled=lambda:False):
    """Fresh, inhibited preflight; no persistence or normal ARM required."""
    if cancelled():return [],0,False,None
    status,run=prepare(client)
    checks,limit=visuals.calibration_checks(client,current)
    if cancelled() or not all(ok for _,ok,_ in sweep_checks(checks,run)):
        return checks,limit,False,None
    try:
        release(client)
        checks,limit=visuals.calibration_checks(client,current)
        if all(ok for _,ok,_ in checks) and not cancelled():
            drive=tuple(client.read(p.GET_DRIVE))
            if not cancelled():
                client.write(p.CAL_START,current)
                return checks,limit,True,drive
    except DeviceRejected:
        # Rejected controller command is distinct from uncertain link outcome.
        client.write(p.SET_ENABLE_HOLD,1)
        raise
    client.write(p.SET_ENABLE_HOLD,1)
    return checks,limit,False,None

def configure_verified(client,opcode,get_opcode,*values):
    """Read before and after an explicit configuration command."""
    before=tuple(client.read(get_opcode))
    monitor=configure(client,opcode,*values)
    actual=tuple(client.read(get_opcode))
    if actual!=tuple(values):
        raise ValueError("Controller configuration readback mismatch; not saved.")
    return monitor,before,actual

def motor_current_settings(drive,nominal_ma,legacy=False):
    """Factory Ma stores index*200; nominal command, not measured winding mA."""
    from .profiles import validate_group
    drive=validate_group("Drive",drive)
    ceiling=min(2047,drive[7]-1) if legacy else 3000
    if type(nominal_ma) is not int or not 1<=nominal_ma<=ceiling:
        raise ValueError("Current command must be 1–{} (independent raw ADC trip {}). No settings changed.".format(ceiling,drive[7]))
    return drive[:2]+(nominal_ma,)+drive[3:]

def set_motor_current(client,nominal_ma,legacy=False):
    before=tuple(client.read(p.GET_DRIVE))
    desired=motor_current_settings(before,nominal_ma,legacy)
    monitor=configure(client,p.SET_DRIVE,*desired)
    actual=tuple(client.read(p.GET_DRIVE))
    if actual!=desired:raise ValueError("Motor current readback mismatch; not saved.")
    return monitor,before,actual


def apply_configuration(client,changed,baseline,mode=None,persist=False,expected_mode=None):
    """Only write explicitly changed groups, after verifying current baseline.
    Report verified partial application. Never save after a rejected group.
    """
    from . import profiles
    baseline=profiles.validate(baseline)
    changed={name:profiles.validate_group(name,values) for name,values in changed.items()}
    if mode is not None and mode not in range(6):raise ValueError("Invalid mode.")
    # Check *all* groups before writes, so save cannot persist unexpected edits.
    if profiles.read_groups(client)!=baseline or (expected_mode is not None and client.status()["mode"]!=expected_mode):
        raise ValueError("Controller settings changed since readback. Read all settings again; nothing written.")
    status,run=prepare(client)
    if status["faults"]&~72:raise ValueError("Hardware fault remains; no settings written.")
    applied={};generation=None;error=None
    put={ "Protection":p.SET_CONFIG,"PID":p.SET_PID,"Motion":p.SET_MOTION,"Drive":p.SET_DRIVE,"Travel":p.SET_LIMITS }
    for name,get,_ in profiles.GROUPS:
        if name not in changed:continue
        try:
            client.write(put[name],*changed[name])
            actual=tuple(client.read(get))
            if actual!=changed[name]:raise ValueError("readback mismatch")
            applied[name]=actual
        except (ValueError,DeviceRejected) as exc:
            error=name+" failed: "+str(exc)+". Flash not saved; read all settings before continuing."
            break
    if error is None and mode is not None:
        try:
            client.write(p.SELECT_MODE,mode)
            if client.status()["mode"]!=mode:raise ValueError("mode readback mismatch")
        except (ValueError,DeviceRejected) as exc:error="Mode failed: "+str(exc)+". Flash not saved."
    if error is None and persist:
        try:generation=save(client)
        except (ValueError,DeviceRejected) as exc:error="RAM applied; flash save failed: "+str(exc)
    return applied,generation,error,(client.status(),client.run_status())

def arm_motor(client):
    """Explain known interlocks before releasing setup inhibit. No blind retry."""
    status,run=client.status(),client.run_status()
    if run["flags"]&1 or status["state"]==2:
        return status,run
    if status["faults"] or run["pending_fault"]:
        raise ValueError("Motor not enabled: fault {} / pending {}. Copy full report; resolve or acknowledge the fault before enabling.".format(status["faults"],run["pending_fault"]))
    if not run["flags"]&4:raise ValueError("Motor not enabled: current feedback unavailable. Open Diagnostics.")
    if not run["flags"]&8:raise ValueError("Motor not enabled: calibrated encoder feedback unavailable. Open Calibration.")
    if not client.read(p.GET_STORAGE)[0]:raise ValueError("Motor not enabled: save configuration, program calibration if needed, then reboot.")
    if status["position_lost"]:raise ValueError("Motor not enabled: position lost. After a settings save, reboot; otherwise confirm a known reference after acknowledging the fault.")
    if status["mode"]!=0 and not run["flags"]&p.RUN_REFERENCE_VALID:
        raise ValueError("Motor not enabled: selected mode needs a confirmed position reference.")
    release(client)
    try:client.write(p.ARM)
    except DeviceRejected as exc:
        # Known rejection, not uncertain delivery. Restore inhibit when supported.
        after=client.run_status()
        if after["flags"]&p.RUN_HOLD_SUPPORTED and not after["flags"]&1:
            client.write(p.SET_ENABLE_HOLD,1)
        raise ValueError("Motor not enabled: ARM rejected. Setup inhibit restored when supported. Check saved settings/reboot, feedback and faults in Diagnostics.") from exc
    status,run=client.status(),client.run_status()
    if status["state"]!=2 or not run["flags"]&1:
        raise ValueError("ARM acknowledged but output is not active (fault {} / pending {}). Copy full report.".format(status["faults"],run["pending_fault"]))
    return status,run
