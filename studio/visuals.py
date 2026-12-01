"""Display-only models and calibration checks. No command writes."""
import math
from . import protocol as p, profiles
from .client import DeviceRejected

def pid_curve(values):
    """Firmware PID arithmetic for a prescribed synthetic error/motion trace.
    This is controller output, not a prediction of motor response."""
    kp,ki,kd,deadband,limit=profiles.validate_group("PID",values)
    q=4096; integral=0; prev=None; rows=[]
    for i in range(201):
        target=1000
        actual=0 if i<30 else min(1000,(i-30)*10)
        error=target-actual; delta=0 if prev is None else actual-prev;prev=actual
        pd=kp*error-kd*delta
        nxt=max(-limit*q,min(limit*q,integral+ki*error))
        if abs(pd+nxt)<=limit*q or (pd+nxt>limit*q and error<0) or (pd+nxt<-limit*q and error>0):
            integral=nxt
        # Sample 130 still moves by 10 counts; it is not stationary.
        if i>130 and abs(error)<=deadband:
            integral=0;pterm=iterm=dterm=out=0
        else:
            pterm=kp*error/q;iterm=integral/q;dterm=-kd*delta/q
            out=math.trunc(max(-limit*q,min(limit*q,pd+integral))/q)
        rows.append((i,pterm,iterm,dterm,out))
    return rows

def phase_feedback(bench):
    b=dict(zip(p.BENCH_FIELDS,bench))
    valid=bool(b["flags"]&8) and b["board_status"]==0
    a=b["offset2"]-b["slot2"];c=b["slot1"]-b["offset1"]
    return b, (a,c) if valid else None

BLOCKERS=(
    ("Sweep idle","Stop the current calibration sweep."),
    ("Output disabled","Disable motor output first."),
    ("Teaching inactive","Finish or cancel travel teaching."),
    ("External enable","Studio releases setup inhibit at Start. Select L/H for the physical signal or Hold to ignore it. Hold requires independent power stop."),
    ("Current feedback","ADC feedback is stale or invalid; investigate before moving."),
    ("Raw encoder","No valid raw encoder sample."),
    ("Control tick","Wait for a fresh position control tick."),
    ("Drive configured","Drive configuration is unavailable."),
    ("Settings loaded at boot","Older firmware requires saved settings before a sweep. Update MOTOR firmware to calibrate directly."),
    ("Travel limits off","Disable travel limits for the unloaded sweep."),
    ("Latched faults","Inspect diagnostics. After healthy idle recovery, explicitly acknowledge a timing fault; other active faults must be resolved."),
    ("Pending faults","A pending fault prevents calibration."),
    ("Inhibit request","Disable output and resolve the inhibit before continuing."),
)
def firmware_checks(mask,limit,current):
    # Bit 8 is retired for the initial sweep; still honor older firmware
    # which explicitly reports this bit as a blocker.
    checks=[(name,not bool(mask&(1<<i)),why) for i,(name,why) in enumerate(BLOCKERS) if i!=8 or mask&256]
    if mask&~8191:checks.append(("Unknown blocker",False,"Update Studio to match firmware."))
    checks.append(("Current request",0<current<=limit,"Choose a positive current within the phase limit."))
    return checks

def calibration_checks(client,current):
    try:
        mask,limit=client.read(p.CAL_READINESS)
    except DeviceRejected as exc:
        if exc.status!=3:raise
    else:
        return firmware_checks(mask,limit,current),limit
    # Old firmware: only an estimate; it cannot expose all internal guards.
    try:checks,limit=legacy_checks(client,current)
    except DeviceRejected:checks,limit=[],0
    checks.append(("Firmware readiness support",False,"Update to a firmware build with authoritative readiness reporting."))
    return checks,limit

def legacy_checks(client,current):
    b=dict(zip(p.BENCH_FIELDS,client.read(p.GET_BENCH)))
    s=client.status();r=client.run_status()
    d=client.read(p.GET_DRIVE);storage=client.read(p.GET_STORAGE)
    limits=client.read(p.GET_LIMITS)
    checks=[
      ("Board startup",b["board_status"]==0,"Board startup failed."),
      ("Raw encoder",bool(b["flags"]&2),"No valid raw encoder reading."),
      ("Current feedback",bool(b["flags"]&8) and bool(r["flags"]&4),"ADC feedback is stale; firmware/hardware investigation required."),
      ("Settings saved",bool(storage[0]),"With EN inactive, save motor configuration, then reboot."),
      ("External enable",bool(r["flags"]&2),"External EN must be active for the sweep."),
      ("Output disabled",not (r["flags"]&1) and s["state"]!=2,"Disable motor output first."),
      ("Travel limits off",not limits[2] and not (r["flags"]&16),"Disable travel limits and finish teaching."),
      ("Faults",not ((s["faults"]&~72) or r["pending_fault"]),"A non-calibration fault or pending fault is present."),
      ("Current request",0<current<=d[2],"Choose a positive current no higher than the configured phase limit."),
    ]
    return checks,d[2]

def checks_text(checks):
    return "\n".join(("OK  " if ok else "BLOCKED  ")+name+("" if ok else ": "+why) for name,ok,why in checks)

def storage_blockers(status,run,program=False):
    """Read-only preflight; the controller repeats its own checks at write time."""
    reasons=[]
    if run["flags"]&1 or status["state"]==2:reasons.append("Disable motor output.")
    if run["flags"]&2:reasons.append("Effective EN still active; configuration safety inhibit was not confirmed.")
    if run["flags"]&16:reasons.append("Finish or cancel travel-limit teaching.")
    if run["pending_fault"]:reasons.append("Resolve the pending controller fault.")
    if status["faults"]&~72:reasons.append("Resolve faults other than missing calibration/reference.")
    if status["state"] not in (0,3):reasons.append("Controller must be Off or in an allowed calibration fault state.")
    return reasons

def next_action(status,run):
    if not run["flags"]&4:
        return "Current feedback unavailable: check motor supply and Diagnostics before attempting motion."
    if status["faults"]&~72 or run["pending_fault"]:
        return "Controller fault. Disable output and copy full report."
    if status.get("mode")==5 and run["flags"]&1 and not run["flags"]&8 and not status["faults"]:
        return "OPEN output active; no calibrated position or travel protection. Keep the motor uncoupled."
    if not run["flags"]&8 or status["faults"]&8:
        return "Calibrated feedback unavailable. Open Calibrate motor to inspect readiness."
    if status["faults"]:
        return "With external EN inactive, inspect and acknowledge the fault."
    if run["flags"]&1:
        if status.get("mode")==0 and not run["flags"]&32:
            return "Relative Step/Dir enabled. Absolute machine reference is not established; hardware stop remains independent."
        return "Motor output active. Keep the mechanism clear; hardware stop remains independent."
    if status["position_lost"] or (status.get("mode")!=0 and not run["flags"]&32):
        return "Position reference unconfirmed. Disable output and external EN, then set a known reference."
    return "Motor output off. Select the required mode and review limits before arming."

def sweep_curves(samples):
    """Unwrap measured raw samples and plot relative forward/reverse travel.
    Normalize direction solely for display; no change to stored encoder data.
    """
    from .calibration import signed_delta
    if not samples:return [],[]
    if len(samples)>401:raise ValueError("Too many sweep samples")
    direction=next((1 if signed_delta(a,b)>0 else -1 for a,b in zip(samples,samples[1:]) if signed_delta(a,b)),1)
    total=0;forward=[];reverse=[]
    for i,raw in enumerate(samples):
        if i:total+=signed_delta(samples[i-1],raw)*direction
        target=(i if i<=200 else 400-i)*360/200
        point=(target,total*360/16384)
        if i<=200:forward.append(point)
        if i>=200:reverse.append(point)
    return forward,reverse
