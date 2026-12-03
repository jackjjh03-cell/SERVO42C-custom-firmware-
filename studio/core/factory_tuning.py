"""Bounded, opt-in factory PID trial runner; host-sampled response, not a
control-rate system identifier. No flash writes, no automatic gain application.
"""
import math
import time
try:
    from .factory_motion import plan_increment,nominal_encoder_delta
except ImportError:
    from factory_motion import plan_increment,nominal_encoder_delta

PROFILES=("Precision","Balanced","Speed","Quiet (effort proxy)")
DEPTHS=("Quick","Thorough")
WEIGHTS=((5,4,1,1),(3,3,2,1),(2,1,5,1),(2,2,1,5))

def signed32(n):
    return ((n+0x80000000)&0xffffffff)-0x80000000

def delta48(value,origin):
    return ((value-origin+(1<<47))&((1<<48)-1))-(1<<47)

def check_cancel(cancel):
    if cancel.is_set():raise RuntimeError("Tuning cancelled")

def read_fields(c,fields,cancel):
    result={}
    for i in fields:
        check_cancel(cancel)
        result[i]=c.query(i)
    check_cancel(cancel)
    return result

def encoder_position(c,cancel=None):
    def check():
        if cancel is not None:check_cancel(cancel)
    check()
    sample=(c.encoder_sample_checked(2,check) if hasattr(c,"encoder_sample_checked") else c.encoder_sample(2))
    check()
    if sample is None:raise RuntimeError("No valid native multi-turn encoder feedback")
    return sample[1]

def expected_increment(degrees,geometry,microsteps):
    args,count=plan_increment(degrees,geometry,microsteps,1)
    # Factory settings.c: WS_PULSE_SCALE = (8192 + microsteps/2)/microsteps.
    # The position ISR scales accumulated pulses by this integer and motor
    # geometry. Relative displacement is approximate within endpoint rounding;
    # the emitted pulse count itself is exact.
    return count,nominal_encoder_delta(count if args[0]&128 else -count,geometry,microsteps)

# Settings that affect the native trial, not changing telemetry.
CONTEXT_FIELDS=(0,3,4,5,6,7,8,11,12,13,14,19,21,22,23,34,35,36,37)
METRICS=("rms_error","overshoot","settle_s","rms_demand","samples")
def tuning_context(data):
    try:values=tuple(data[i] for i in CONTEXT_FIELDS)
    except (KeyError,IndexError,TypeError):return None
    return values if all(type(v) is int for v in values) else None

def candidates(gains):
    if len(gains)!=3 or any(type(v) is not int or not 0<=v<=65535 for v in gains) or not gains[0]:
        raise ValueError("Need valid nonzero factory Kp and native PID gains")
    kp,ki,kd=gains
    # One axis at a time; a zero gain remains disabled.
    options=[tuple(gains)]
    for axis,value in enumerate(gains):
        if not value:continue
        step=max(1,value//8)
        for direction in (-1,1):
            draft=list(gains)
            draft[axis]=min(65535,max(1 if axis==0 else 0,value+direction*step))
            if tuple(draft) not in options:options.append(tuple(draft))
    return tuple(options)

def score(metrics,profile):
    if profile not in PROFILES:raise ValueError("Unknown tuning objective")
    values=[metrics[k] for k in ("rms_error","overshoot","settle_s","rms_demand")]
    if any(not math.isfinite(x) or x<0 for x in values):
        raise ValueError("Invalid measured trial metrics")
    return sum(w*x for w,x in zip(WEIGHTS[PROFILES.index(profile)],
        (values[0]/256,values[1]/256,values[2],values[3]/4000)))

def trial_score(t,profile):
    return max(score(t.get("forward",t["metrics"]),profile),
               score(t.get("reverse",t["metrics"]),profile))

def choose(trials,profile):
    if profile not in PROFILES or not trials:raise ValueError("No eligible PID trials")
    return min(trials,key=lambda t:trial_score(t,profile))

def consistent(a,b,profile):
    x,y=trial_score(a,profile),trial_score(b,profile)
    return abs(x-y)<=max(.02,.20*max(x,y))

def combined_candidate(trials,baseline,profile):
    # Combine only individually beneficial terms, measured against the same
    # baseline. Interaction is unknown until the combined trial is tested.
    base=trial_score(trials[0],profile)
    margin=max(.02,.05*base)
    result=list(baseline);changed=0
    for axis in range(3):
        eligible=[t for t in trials[1:] if t["gains"][axis]!=baseline[axis]
                  and all(t["gains"][i]==baseline[i] for i in range(3) if i!=axis)
                  and trial_score(t,profile)<=base-margin]
        if eligible:
            result[axis]=choose(eligible,profile)["gains"][axis];changed+=1
    return tuple(result) if changed>=2 else None

def measure(c,degrees,cancel,clock=time.monotonic,sleep=time.sleep):
    if cancel.is_set():raise RuntimeError("Tuning cancelled")
    if c.query(25)!=0:raise RuntimeError("Native motion not idle")
    geometry=read_fields(c,(11,3),cancel)
    count,target=expected_increment(degrees,geometry[11],geometry[3])
    origin=encoder_position(c,cancel)
    if c.start_increment(degrees,1,(1,6),cancel)!=count:
        raise RuntimeError("Trial pulse count differs from verified geometry")
    start=clock();last=start;rows=[];stable_since=None;idle_since=None
    while True:
        if cancel.is_set():raise RuntimeError("Tuning cancelled")
        if clock()-start>15:raise RuntimeError("Trial timed out; no additional motion")
        data=read_fields(c,(25,24,26,27,32),cancel)
        state=data[25];enabled=data[24];fault=data[26]
        error=signed32(data[27]);demand=signed32(data[32])
        relative=delta48(encoder_position(c,cancel),origin)
        now=clock()
        if not enabled or fault or state not in (0,2):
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
            "samples":len(rows),"trace":rows,"target":target}

def run_trials(c,profile,cancel,measure_move=measure,progress=None,depth="Thorough"):
    if profile not in PROFILES:raise ValueError("Unknown tuning objective")
    if depth not in DEPTHS+("Performance",):raise ValueError("Unknown tuning depth")
    c.disabled()
    if c.identify()!=2 or not c.trial_supported():
        raise ValueError("Select UART with RAM-only tuning support and disable output")
    data=read_fields(c,sorted(set(CONTEXT_FIELDS)|{24,25,26,39}),cancel)
    if any(data[i]!=v for i,v in ((0,2),(7,1),(19,65535),(24,0),(25,0),(26,0),(34,0),(35,1),(36,1),(37,1),(39,0))):
        raise ValueError("Need an idle, protected and calibrated motor with no fault")
    if not 0<=data[4]<=2400 or not 0<data[13]<=1200:
        raise ValueError("Need a valid stored OPEN Ma setting and nonzero PWM command")
    baseline=tuple(data[i] for i in (21,22,23))
    context=tuning_context(data)
    if context is None:raise ValueError("Incomplete native tuning configuration")
    trials=[]
    options=list(candidates(baseline))
    # Quick assesses the dominant proportional term, repeats the baseline
    # and promising candidate. Thorough also explores I/D and interactions.
    if depth=="Quick":options=[g for g in options if g[1:]==baseline[1:]]
    performance=depth=="Performance"
    if performance:options=[baseline]*3
    max_trials=3 if performance else len(options)+(2 if depth=="Quick" else 3)
    reference=None
    def require_context(gains):
        expected=tuple(gains[i-21] if 21<=i<=23 else v for i,v in zip(CONTEXT_FIELDS,context))
        if tuning_context(read_fields(c,CONTEXT_FIELDS,cancel))!=expected:
            raise RuntimeError("Native tuning configuration changed; no additional enable or movement")
    def run_one(gains):
        nonlocal reference
        index=len(trials)
        if progress:progress(("Performance test " if performance else "PID trial ")+str(index+1),index,max_trials)
        if cancel.is_set():raise RuntimeError("Tuning cancelled")
        try:
            require_context(baseline)
            before=encoder_position(c,cancel)
            if reference is None:reference=before
            if abs(delta48(before,reference))>364:
                raise RuntimeError("Starting position drifted while released; no additional enable or movement")
            if not performance:c.stage_trial_gains(gains,cancel)
            require_context(gains)
            if abs(delta48(encoder_position(c,cancel),reference))>364:
                raise RuntimeError("Starting position drifted during gain staging; no additional enable or movement")
            check_cancel(cancel)
            if not c.release_inhibit(cancel):raise RuntimeError("Trial enable not confirmed")
            if cancel.is_set():raise RuntimeError("Tuning cancelled")
            origin=encoder_position(c,cancel)
            if reference is None:reference=origin
            if abs(delta48(origin,reference))>364:
                raise RuntimeError("Starting position drifted; no additional test movement")
            require_context(gains)
            forward=measure_move(c,10,cancel)
            require_context(gains)
            reverse=measure_move(c,-10,cancel)
            if cancel.is_set():raise RuntimeError("Tuning cancelled")
            if abs(delta48(encoder_position(c,cancel),origin))>364:
                raise RuntimeError("Trial did not return to its starting position")
            require_context(gains)
            trial={"gains":gains,"metrics":{k:(forward[k]+reverse[k])/2 for k in METRICS},
                   "forward":forward,"reverse":reverse}
            trial["score"]=trial_score(trial,profile)
            trials.append(trial)
        finally:
            c.inhibit()
            if c.trial_active() or tuple(c.query(i) for i in (21,22,23))!=baseline:
                raise IOError("Original gain rollback not confirmed; inspect controller")
        if tuning_context(read_fields(c,CONTEXT_FIELDS,cancel))!=context:
            raise RuntimeError("Native tuning configuration changed; discard trial results")
        if progress:progress("PID trial restored",len(trials),max_trials)
        return trial
    for gains in options:run_one(gains)
    initial=trials[0]
    if performance:
        if progress:progress("Performance test complete",3,3)
        return {"baseline":baseline,"trials":trials,"recommended":initial,
                "reason":"Three measured forward/reverse response pairs; gains unchanged",
                "objective":"Performance","context":context}
    combined=combined_candidate(trials,baseline,profile) if depth=="Thorough" else None
    if combined is not None:run_one(combined)
    candidate_trials=list(trials[1:])
    baseline_repeat=run_one(baseline)
    recommendation=initial
    reason="No repeatable improvement over the existing gains"
    best=choose(candidate_trials or [initial],profile)
    if not consistent(initial,baseline_repeat,profile):
        reason="Baseline response changed; keep original gains and investigate"
    elif best["gains"]!=baseline:
        baseline_score=min(initial["score"],baseline_repeat["score"])
        margin=max(.02,.05*baseline_score)
        if best["score"]<=baseline_score-margin:
            repeated=run_one(best["gains"])
            if consistent(best,repeated,profile) and repeated["score"]<=baseline_score-margin:
                recommendation=best
                reason="Improvement confirmed on repeat forward/reverse trials"
            else:reason="Candidate improvement did not repeat; keep original gains"
    if progress:progress("PID trials complete",max_trials,max_trials)
    return {"baseline":baseline,"trials":trials,"recommended":recommendation,
            "reason":reason,"objective":profile,"context":context}

def run_session_trials(c,profile,cancel,measure_move=measure,progress=None,depth="Thorough",restore_hold=False):
    """Run a bounded test from disabled or previously owned stationary UART.
    Restore holding only on successful completion and fresh verification.
    """
    if not restore_hold:
        return run_trials(c,profile,cancel,measure_move,progress,depth)
    check_cancel(cancel)
    data=read_fields(c,(0,7,19,24,25,26,31,34,35,36,37,39),cancel)
    if any(data[i]!=v for i,v in ((0,2),(7,1),(19,65535),(24,1),(25,0),(26,0),(31,1),(34,0),(35,1),(36,1),(37,1),(39,0))):
        raise ValueError("Previously enabled UART hold no longer confirmed")
    if c.pc_inhibited() or c.exchange(0x8d,[0xfb],4)!=1 or c.exchange(0x8d,[0xf6],4)!=3:
        raise ValueError("Owned holding output no longer confirmed")
    origin=encoder_position(c,cancel)
    context=tuning_context(read_fields(c,CONTEXT_FIELDS,cancel))
    try:
        c.inhibit()
        check_cancel(cancel)
        if abs(delta48(encoder_position(c,cancel),origin))>364:raise RuntimeError("Position changed on release; test cancelled")
        report=run_trials(c,profile,cancel,measure_move,progress,depth)
        check_cancel(cancel)
        c.disabled()
        if tuning_context(read_fields(c,CONTEXT_FIELDS,cancel))!=context:
            raise RuntimeError("Configuration changed; leave output disabled")
        if abs(delta48(encoder_position(c,cancel),origin))>364:
            raise RuntimeError("Position drifted; leave output disabled")
        if not c.release_inhibit(cancel):raise RuntimeError("Holding restoration not confirmed")
        check_cancel(cancel)
        report["restored_hold"]=True
        return report
    except BaseException:
        c.inhibit()
        raise
