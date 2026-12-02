"""Bounded, opt-in factory PID trial runner; host-sampled response, not a
control-rate system identifier. No flash writes, no automatic gain application.
"""
import math
import time

PROFILES=("Precision","Balanced","Speed","Quiet (effort proxy)")
WEIGHTS=((5,4,1,1),(3,3,2,1),(2,1,5,1),(2,2,1,5))

def signed32(n):
    return ((n+0x80000000)&0xffffffff)-0x80000000

def candidates(gains):
    if len(gains)!=3 or any(type(v) is not int or not 0<=v<=65535 for v in gains) or not gains[0]:
        raise ValueError("Need valid nonzero factory Kp and native PID gains")
    kp,ki,kd=gains
    # Small perturbations from known gains. Leave integral gain unchanged.
    return tuple(dict.fromkeys((tuple(gains),
        (max(1,kp-kp//8),ki,max(0,kd-kd//8)),
        (min(65535,kp+kp//8),ki,min(65535,kd+kd//8)))))

def choose(trials,profile):
    if profile not in PROFILES or not trials:raise ValueError("No eligible PID trials")
    weights=WEIGHTS[PROFILES.index(profile)]
    def score(t):
        m=t["metrics"]
        return sum(w*x for w,x in zip(weights,(m["rms_error"]/256,m["overshoot"]/256,
            m["settle_s"],m["rms_demand"]/4000)))
    return min(trials,key=score)

def measure(c,degrees,cancel,clock=time.monotonic,sleep=time.sleep):
    if cancel.is_set():raise RuntimeError("Tuning cancelled")
    if c.query(25)!=0:raise RuntimeError("Native motion not idle")
    origin=c.query(38)
    c.start_increment(degrees,1,(1,6),cancel)
    target=round(degrees*65536/360)
    start=clock();last=start;rows=[];stable_since=None;idle_since=None
    while True:
        if cancel.is_set():raise RuntimeError("Tuning cancelled")
        if clock()-start>15:raise RuntimeError("Trial timed out; no additional motion")
        state=c.query(25)
        enabled=c.query(24);fault=c.query(26)
        error=signed32(c.query(27));demand=signed32(c.query(32))
        relative=signed32(c.query(38)-origin)
        valid=all(c.query(i)==v for i,v in ((34,0),(35,1),(36,1),(37,1)))
        now=clock()
        if not enabled or fault or not valid or state not in (0,2):
            raise RuntimeError("Native motor or calibration fault during trial")
        if now-last>.6 or abs(demand)>=4000 or abs(error)>=2048:
            raise RuntimeError("Trial rejected: slow feedback, excess error or output demand")
        if abs(relative)>abs(target)+728 or (target>0 and relative< -364) or (target<0 and relative>364):
            raise RuntimeError("Trial exceeded nominal response envelope")
        rows.append((now-start,error,demand,relative));last=now
        if state==0:
            if idle_since is None:idle_since=now
            if abs(relative-target)<=364 and abs(error)<=182:
                if stable_since is None:stable_since=now
                if now-stable_since>=.5 and len(rows)>=5:break
            else:stable_since=None
            if now-idle_since>3:raise RuntimeError("Trial did not settle at the commanded endpoint")
        else:
            idle_since=stable_since=None
        sleep(.035)
    direction=1 if target>0 else -1
    return {"rms_error":math.sqrt(sum(r[1]**2 for r in rows)/len(rows)),
            "overshoot":max(0,max(direction*(r[3]-target) for r in rows)),
            "settle_s":max(0,stable_since-idle_since),
            "rms_demand":math.sqrt(sum(r[2]**2 for r in rows)/len(rows)),
            "samples":len(rows)}

def run_trials(c,profile,cancel,measure_move=measure,progress=None):
    if profile not in PROFILES:raise ValueError("Unknown tuning objective")
    c.disabled()
    if c.identify()!=2 or not c.trial_supported():
        raise ValueError("Select UART with RAM-only tuning support and disable output")
    data=c.report()
    if any(data[i]!=v for i,v in ((7,1),(19,65535),(24,0),(25,0),(26,0),(34,0),(35,1),(36,1),(37,1),(39,0))):
        raise ValueError("Need an idle, protected and calibrated motor with no fault")
    if not 0<data[4]<=2400 or not 0<data[13]<=1200:
        raise ValueError("Need a verified nonzero current and PWM command")
    baseline=tuple(data[i] for i in (21,22,23))
    trials=[]
    options=list(candidates(baseline))
    for index,gains in enumerate(options):
        if progress:progress("PID trial "+str(index+1),index,len(options))
        if cancel.is_set():raise RuntimeError("Tuning cancelled")
        try:
            c.stage_trial_gains(gains)
            if cancel.is_set():raise RuntimeError("Tuning cancelled")
            if not c.release_inhibit(cancel):raise RuntimeError("Trial enable not confirmed")
            if cancel.is_set():raise RuntimeError("Tuning cancelled")
            forward=measure_move(c,10,cancel)
            if cancel.is_set():raise RuntimeError("Tuning cancelled")
            reverse=measure_move(c,-10,cancel)
            if tuple(c.query(i) for i in (21,22,23))!=gains:
                raise RuntimeError("PID gains changed during trial")
            trials.append({"gains":gains,"metrics":{k:(forward[k]+reverse[k])/2 for k in forward}})
        finally:
            # Never return to origin or retry a failed motion. Disable and
            # restore original gains even after a failed or cancelled trial.
            c.inhibit()
            if c.trial_active() or tuple(c.query(i) for i in (21,22,23))!=baseline:
                raise IOError("Original gain rollback not confirmed; inspect controller")
        if progress:progress("PID trial restored",index+1,len(options))
    return {"baseline":baseline,"trials":trials,"recommended":choose(trials,profile)}
