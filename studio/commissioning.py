"""Verified configuration transactions using the selected EN mode."""
import time
from . import protocol as p, visuals
from .client import DeviceRejected

SETUP_COMMANDS={p.SET_CONFIG,p.SET_PID,p.SET_MOTION,p.SET_DRIVE,p.SET_LIMITS,p.SELECT_MODE,p.ACK,p.CONFIRM_REFERENCE,p.TEACH_BEGIN}
def prepare(client, recover=False):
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
    status,run=prepare(client,recover=False)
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
        names={0:"No detail",1:"Flash timing setup",2:"Flash permission or busy",3:"Operation mode",4:"Busy timeout",5:"Return to read mode",6:"Erase verification",7:"Not erased",8:"Program verification",9:"Safety preflight (bitmask)",10:"Settings record validation/readback",11:"Sector unlock readback",12:"Flash protection alarm"}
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


def begin_sweep(client,current,cancelled=lambda:False,verify_storage=False):
    """Fresh, inhibited preflight; no persistence or normal ARM required."""
    if cancelled():return [],0,False,None
    status,run=prepare(client)
    checks,limit=visuals.calibration_checks(client,current)
    if cancelled() or not all(ok for _,ok,_ in sweep_checks(checks,run)):
        return checks,limit,False,None
    if verify_storage:
        # Do not expose the power stage or collect a sweep that cannot be
        # committed. Verify flash with output inhibited before releasing EN.
        save(client)
        if cancelled():return checks,limit,False,None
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
    if desired==before:return (client.status(),client.run_status()),before,before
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
    if status["faults"]==8 and not run["pending_fault"] and not run["flags"]&8:
        raise ValueError("Fault 8: calibrated angle unavailable. Open Calibration and inspect raw encoder and LUT. Do not clear or bypass the fault.")
    if status["faults"] or run["pending_fault"]:
        raise ValueError("Motor not enabled: fault {} / pending {}. Copy full report; resolve or acknowledge the fault before enabling.".format(status["faults"],run["pending_fault"]))
    if not run["flags"]&4:raise ValueError("Motor not enabled: current feedback unavailable. Open Diagnostics.")
    uncal_open=status.get("mode")==5 and not run["flags"]&8
    if uncal_open:
        version=client.read(p.HELLO)
        if version[:3]<(0,1,30) or version[3]&p.CAP_DIAGNOSTIC_ONLY:
            raise ValueError("OPEN without calibration requires matching MOTOR firmware 0.1.30 or newer.")
        bench=dict(zip(p.BENCH_FIELDS,client.read(p.GET_BENCH)))
        if not bench["flags"]&2 or bench["board_status"]:
            raise ValueError("OPEN requires a healthy raw encoder and board.")
        if client.read(p.GET_LIMITS)[2] or client.read(p.GET_CONFIG)[6]!=0:
            raise ValueError("Uncalibrated OPEN requires travel limits disabled and Monitor policy. Otherwise calibrate first.")
    elif not run["flags"]&8:raise ValueError("Motor not enabled: calibrated encoder feedback unavailable. Open Calibration.")
    if not client.read(p.GET_STORAGE)[0]:raise ValueError("Motor not enabled: save configuration, program calibration if needed, then reboot.")
    if not uncal_open and status["position_lost"]:raise ValueError("Motor not enabled: position lost. After a settings save, reboot; otherwise confirm a known reference after acknowledging the fault.")
    if not uncal_open and status["mode"]!=0 and not run["flags"]&p.RUN_REFERENCE_VALID:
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

def rpm_counts(value):
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
    try:
        if len(value)>64:raise ValueError("Enter a valid positive RPM.")
        rpm=Decimal(value)
        if not rpm.is_finite() or rpm<=0 or rpm>Decimal(1000000)*60/65536:
            raise ValueError("Enter a positive RPM within the supported range.")
        count=int((rpm*65536/60).to_integral_value(rounding=ROUND_HALF_UP))
        if not 1<=count<=1000000:raise ValueError("RPM is outside the supported range.")
        return count
    except (InvalidOperation,TypeError):raise ValueError("Enter a valid positive RPM.") from None

def directional_motion(client,mode,value,lease=0):
    """Fresh mode/enable/feedback checks; no implicit ARM or mode change."""
    from .presentation import relative_target
    status,run=client.status(),client.run_status()
    if mode not in (1,2,3) or status["mode"]!=mode:
        raise ValueError("Apply the requested UART mode first.")
    if status["state"]!=2 or run["flags"]&47!=47 or status["faults"] or run["pending_fault"] or status["position_lost"]:
        raise ValueError("Motion unavailable: enable motor with valid calibration/reference and no faults.")
    if mode==1:
        if not value or lease:raise ValueError("Enter a nonzero relative distance.")
        deadband=client.read(p.GET_PID)[3]
        target=relative_target(status,run,value,deadband)
        lo,hi,enabled=client.read(p.GET_LIMITS)
        if enabled and not lo<=target<=hi:raise ValueError("Relative target exceeds travel limits.")
        client.write(p.MOVE_ABS,target)
        return "Relative move accepted — target {} counts.".format(target)
    if not value or (mode==2 and lease!=0) or (mode==3 and not 1<=lease<=65535):
        raise ValueError("Invalid speed or jog duration.")
    limit=client.read(p.GET_MOTION)[0]
    if abs(value)>limit:
        raise ValueError("Requested speed exceeds configured maximum {:.2f} RPM. Change Motor setup / Motion limits or lower RPM.".format(limit*60/65536))
    client.write(p.SET_RATE,value,lease)
    return "{} accepted — {:.2f} RPM{}.".format("Jog" if mode==3 else "Velocity",value*60/65536," for {} ms".format(lease) if lease else "")

def zero_reference(client):
    status,run=prepare(client)
    if status["state"]!=0 or status["faults"] or not run["flags"]&8:
        raise ValueError("Cannot set zero: resolve faults and complete calibration first.")
    # A newly applied inhibit may reset the firmware healthy dwell.
    dwell=client.read(p.GET_CONFIG)[5]
    if dwell>5000:raise ValueError("Reference clear dwell exceeds supported wait.")
    time.sleep(dwell/1000+.025)
    return configure(client,p.CONFIRM_REFERENCE,0)

def enable_pc_control(client,allow_local_zero=False,mode=3):
    """Explicit handover to UART motion; no write on failed preflight."""
    if mode not in (1,2,3):raise ValueError('Invalid PC control mode.')
    status,run=client.status(),client.run_status()
    if status["faults"] or run["pending_fault"] or not run["flags"]&12==12:
        raise ValueError("Cannot enable PC control: fault {} / pending {}. Calibration and current feedback must be valid. Use Calibration or Diagnostics.".format(status["faults"],run["pending_fault"]))
    if not client.read(p.GET_STORAGE)[0]:
        raise ValueError("Cannot enable PC control: settings are not stored. Save settings and reboot.")
    if run["flags"]&1 or status["state"]==2:
        if status["mode"]!=mode:raise ValueError("Disable the active motor before switching to PC control.")
        return status,run
    # Do not silently replace a machine reference, especially with limits.
    if status["position_lost"] or not run["flags"]&p.RUN_REFERENCE_VALID:
        if not allow_local_zero or client.read(p.GET_LIMITS)[2]:
            raise ValueError("Confirm a known mechanical reference first. Local zero is not allowed with travel limits.")
        status,run=zero_reference(client)
        if status["position_lost"] or not run["flags"]&p.RUN_REFERENCE_VALID:
            raise ValueError("Local zero did not verify; motor remains disabled.")
    if status["mode"]!=mode:
        status,run=configure(client,p.SELECT_MODE,mode)
        if status["mode"]!=mode:raise ValueError("PC control mode did not verify.")
    return arm_motor(client)


def step_increment(client,steps,direction):
    """Full motor steps, converted to encoder counts using verified geometry."""
    if steps not in (1,5,10,25,50,100,200) or direction not in (-1,1):
        raise ValueError("Invalid step increment.")
    geometry=client.read(p.GET_DRIVE)[5]
    if geometry not in (25,50):raise ValueError("Unknown motor geometry.")
    divisor=geometry*8
    counts=(steps*65536+divisor//2)//divisor
    return directional_motion(client,1,direction*counts)


def hold_jog(client,rate,cancelled):
    """Renewable firmware lease; cancelled queued actions never start motion."""
    if cancelled():return
    status,run=client.status(),client.run_status()
    if status["mode"]!=1 or status["state"]!=2 or run["flags"]&47!=47 or status["faults"] or run["pending_fault"] or status["position_lost"]:
        raise ValueError("PC jog unavailable: resolve faults and enable PC control.")
    if abs(rate)>client.read(p.GET_MOTION)[0]:raise ValueError("Jog RPM exceeds configured speed.")
    if not cancelled():client.write(p.SET_RATE,rate,500)
