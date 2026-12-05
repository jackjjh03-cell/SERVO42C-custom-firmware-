"""Native controller extensions; all safety decisions are checked by the controller."""
from .core.factory_motion import MotionCancelled
from .core.factory_studio import motion_exchange

SIGNATURE=0x52303232
CALIBRATION_RESTORE_SIGNATURE=0x43414c31
MONITOR_SIGNATURE=0x4d4f4e31
CAL_BUSY_STATES=(1,2,3,6,7,8,9)


def startup_diagnostic(state):
    if not state&0x80:return ""
    return {
        0:"Startup is finishing",
        1:"Startup could not identify the motor geometry",
        2:"Startup requires a valid encoder calibration",
        3:"Startup encountered an encoder or magnet fault",
        4:"Startup is waiting for phase feedback",
        5:"Startup is checking current feedback",
        6:"No saved settings. Press and release Enter on the controller to begin setup",
    }.get(state&0x7f,"Startup diagnostics active")


def read_extension(c,exchange=None,progress_cache=None):
    # A dashboard poll supplies its cancellation-aware serial wrapper;
    # synchronous motion/calibration callers retain the native client.
    exchange=exchange or c.exchange
    if exchange(0x8d,[0xed],4)!=SIGNATURE:return None
    # Record the capability as soon as the signature is confirmed. A
    # timeout in a subsequent status field must not permit legacy fallback
    # on the first snapshot of an ABI-identified native controller.
    c.rework=True
    state=exchange(0x8d,[0xf1],4)
    # Progress is presentation-only and immutable while a sweep is idle.
    # State and physical gates are always queried, including during motion.
    if progress_cache and state not in CAL_BUSY_STATES and progress_cache.get("cal_state")==state:
        progress=progress_cache.get("cal_progress")
    else:progress=exchange(0x8d,[0xf5],4)
    gates=exchange(0x8d,[0xf6],4)
    if state not in range(10) or type(progress) is not int or not 0<=progress<=400 or gates not in range(4):raise IOError('Invalid native calibration/gate status')
    return dict(cal_state=state,cal_progress=progress,gates=gates)


def read_current_reference(c):
    """One explicit diagnostic read; never change current, output or settings."""
    if c.exchange(0x8d,[0xe8],4)!=0x43555231:return None
    offset1=c.exchange(0x8d,[0xe9],4)
    offset2=c.exchange(0x8d,[0xea],4)
    supply=c.exchange(0x8d,[0xeb],4)
    raw1=c.query(42);raw2=c.query(43)
    # Startup offsets are validated by the original factory code against
    # 1861..2234. ADC samples are unsigned 12-bit, not current in mA.
    valid=all(type(x) is int and 1861<=x<=2234 for x in (offset1,offset2))
    valid=valid and all(type(x) is int and 0<=x<=4095 for x in (raw1,raw2,supply))
    return dict(offset1=offset1,offset2=offset2,supply=supply,adc1=raw1,adc2=raw2,
                difference1=offset1-raw1 if valid else None,
                difference2=offset2-raw2 if valid else None,valid=valid)

def current_reference_text(value):
    if value is None:return "Electrical reference readback unavailable on this firmware."
    lines=["Startup offset ADC1: {}".format(value["offset1"]),
           "Startup offset ADC2: {}".format(value["offset2"]),
           "Sample ADC1 / ADC2: {} / {}".format(value["adc1"],value["adc2"]),
           "Supply-scale ADC: {}".format(value["supply"])]
    if value["valid"]:
        lines.append("Offset minus ADC1 / ADC2: {} / {} counts".format(value["difference1"],value["difference2"]))
    else:lines.append("Invalid or uninitialized ADC reference; no difference calculated.")
    lines.append("Sequential diagnostic reads, not simultaneous winding current measurements. Disabled-drive samples may be stale.")
    return "\n".join(lines)

def put16(c,op,value):
    value&=65535
    if c.exchange(op,[value>>8,value&255],1)!=1:raise IOError('Native command rejected; not retransmitted')


def start_calibration(c,cancel):
    c.disabled()
    status=read_extension(c)
    if not status or status['cal_state'] in CAL_BUSY_STATES or status['gates'] or c.query(0)==0:raise ValueError('Disable the drive and select FOC/UART before calibration')
    if cancel.is_set():raise ValueError('Calibration cancelled before transmission')
    if motion_exchange(c,0x8e,[5],1,cancel)!=1:raise IOError('Native calibration request rejected')


def calibration_read_problem(c):
    ext=read_extension(c)
    if not ext:return "Calibration-table readout is not supported by this firmware."
    if ext["cal_state"] in CAL_BUSY_STATES:return "Calibration is still running."
    if ext["cal_state"]==5:return "The last calibration failed or was cancelled."
    if c.query(0)==0:return "Select FOC or UART to read the encoder calibration."
    if c.query(25)!=0:return "Stop commanded movement before reading calibration."
    if ext["gates"] and c.query(0)!=2:return "Disable output before reading in external STEP/DIR mode."
    if c.calibration_fault():return "Calibration fault is active."
    if c.exchange(0x8d,[0xf2],4)!=0:return "Storage fault is active."
    if c.query(34)!=0:return "Encoder fault is active."
    for field,label in ((35,"LUT ready"),(36,"Knot record valid"),(37,"LUT record valid")):
        if c.query(field)!=1:return label+" is not confirmed."
    return ""

def calibration_readable(c):
    return not calibration_read_problem(c)

def read_knots(c,cancel,progress=None):
    if cancel.is_set():raise ValueError("Calibration read cancelled")
    problem=calibration_read_problem(c)
    if problem:raise ValueError(problem)
    out=[]
    for i in range(200):
        if cancel.is_set():raise ValueError("Calibration read cancelled")
        try:v=c.exchange(0xab,[i>>8,i&255],4)
        except IOError as exc:raise IOError("Calibration knot {}/200: {}".format(i+1,exc)) from exc
        if not 0<=v<16384:raise ValueError("Controller rejected calibration knot {}/200 (0x{:08X}); verify calibration validity and matching firmware.".format(i+1,v))
        out.append(v)
        if progress and ((i+1)%10==0):progress("Reading calibration table",i+1,200)
    if cancel.is_set() or not calibration_readable(c):
        raise ValueError("Calibration changed or became invalid during read; no table exported")
    return out


def restore_knots(c,doc,cancel,progress=None):
    """Write a validated same-assembly archive through RAM staging only.
    No retry of a write. Read the staged records before flash commitment,
    then read every committed record. The drive stays inhibited throughout.
    """
    import time
    import json
    from .calibration_archive import decode
    archive=decode(json.dumps(doc))
    knots=archive["knots"];geometry=archive["geometry"]
    def check():
        if cancel.is_set():raise MotionCancelled("Calibration restore cancelled")
    def notify(label,done=0,total=0):
        if progress:progress(label,done,total)
    check()
    c.disabled()
    if c.exchange(0x8d,[0xe6],4)!=CALIBRATION_RESTORE_SIGNATURE:
        raise ValueError("This controller does not support calibration restoration; update the matching firmware.")
    ext=read_extension(c)
    if (not ext or ext["cal_state"] in CAL_BUSY_STATES or ext["gates"] or
            c.query(0) not in (1,2) or c.query(11)!=geometry or
            c.exchange(0x8d,[0xfb],4)!=1 or c.exchange(0x8d,[0xf2],4)!=0):
        raise ValueError("Restore requires an idle, inhibited FOC/UART controller with matching motor geometry.")
    staged=False;commit_requested=False
    try:
        check()
        staged=True  # Lost ACK could still have opened a transfer.
        if c.exchange(0x8e,[7 if geometry==25 else 8],1)!=1:
            staged=False
            raise ValueError("Controller rejected calibration restore admission.")
        for i,value in enumerate(knots):
            check()
            if c.exchange(0xac,[value>>8,value&255],1)!=i+1:
                raise IOError("Staging rejected or out of sequence at record {}/200.".format(i+1))
            if (i+1)%10==0:notify("Staging calibration",i+1,200)
        for i,value in enumerate(knots):
            check()
            if c.exchange(0xab,[0x80,i],4)!=value:
                raise IOError("Staged readback mismatch at record {}/200; no commit requested.".format(i+1))
            if (i+1)%10==0:notify("Verifying staged records",i+1,200)
        check()
        commit_requested=True  # A lost ACK is not permission to retransmit.
        try:ack=c.exchange(0x8e,[9],1)
        except IOError:ack=None
        if ack==0:
            commit_requested=False
            raise ValueError("Controller rejected calibration commit.")
        notify("Writing calibration; do not remove power")
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            # Commit cannot be rolled back once the old marker is cleared.
            if cancel.is_set():
                raise IOError("Commit already requested; keep motor power inhibited and verify calibration after completion.")
            try:state=c.exchange(0x8d,[0xf1],4)
            except IOError:
                time.sleep(.25);continue
            if state==4:break
            if state==6 and ack!=1:
                raise ValueError("Calibration commit was not confirmed and the table is still staged. Use Disable to abort staging before starting a new restore.")
            if state not in (7,8):
                raise ValueError("Controller rejected or failed calibration commitment (state {}).".format(state))
            time.sleep(.25)
        else:raise IOError("Calibration commit outcome unknown; keep power connected and inspect controller status.")
        verified=read_knots(c,cancel,progress)
        if verified!=knots:raise IOError("Committed calibration does not match the archive.")
        c.disabled()
        return verified
    except Exception:
        if staged and not commit_requested:
            # Abort staging via the existing inhibit command; never retry
            # a lost data or commit acknowledgement.
            try:c.stop_disable()
            except (IOError,ValueError):pass
        raise


def motion_ready(c,cancel=None):
    def check():
        if cancel is not None and cancel.is_set():raise MotionCancelled("Motion cancelled before transmission")
    def query(i):
        check();return c.query(i)
    def exchange(op,args,num):
        check();return c.exchange(op,args,num)
    check()
    if c.identify()!=2 or c.pc_inhibited() or c.calibration_fault():raise ValueError('Enable owned, calibrated UART mode first')
    if exchange(0x8d,[0xfb],4)!=1 or exchange(0x8d,[0xf2],4)!=0:raise ValueError('No PC ownership or flash fault')
    if any(query(i)!=v for i,v in ((7,1),(19,65535),(24,1),(25,0),(26,0),(31,1),(34,0),(35,1),(36,1),(37,1),(39,0))):raise ValueError('Native readiness check failed')
    ext=read_extension(c,exchange)
    check()
    if not ext or ext['gates']!=3 or ext['cal_state'] in CAL_BUSY_STATES:raise ValueError('Native gate or calibration state invalid')


def leased_motion(c,speed,ticks,direction,torque,cancel):
    if not 1<=ticks<=2000 or direction not in (-1,1):raise ValueError('Lease must be 1–2000 native ticks')
    if torque:
        if not 1<=abs(speed)<=1000:raise ValueError('Raw experimental torque demand: 1–1000')
    elif not 1<=speed<=127:raise ValueError('Native speed: 1–127 pulses/tick')
    motion_ready(c,cancel)
    if cancel.is_set():raise MotionCancelled('Motion cancelled before transmission')
    put16(c,0xa0,ticks)
    if cancel.is_set():raise MotionCancelled('Motion cancelled before transmission')
    if torque:
        demand=(abs(speed)*direction)&65535
        if motion_exchange(c,0xaa,[demand>>8,demand&255],1,cancel)!=1:raise IOError('Native command rejected; not retransmitted')
    elif motion_exchange(c,0xf6,[speed|(128 if direction==1 else 0)],1,cancel)!=1:raise IOError('Velocity rejected; no automatic retry')


def renew(c,speed,direction,cancel):
    # Never restart a stopped motor as part of renewal. Controller admission
    # also checks active ownership, direction, speed, faults, and the lease.
    if cancel.is_set():raise MotionCancelled('Motion cancelled')
    if c.query(25)!=1 or c.exchange(0x8d,[0xf0],4)==0:raise IOError('Velocity lease ended; explicit enable required')
    if cancel.is_set():raise MotionCancelled('Motion cancelled')
    if motion_exchange(c,0xf6,[speed|(128 if direction==1 else 0)],1,cancel)!=1:raise IOError('Velocity renewal rejected')


def stop_hold(c):
    """Normal jog release; never enable or renew during a stop.

    Owned F6=0 stops continuous pulse progression while retaining native
    position hold. Old firmware rejects it. If the start was cancelled
    before motion admission, the existing idle F7 revokes authorization.
    Callers must use verified Disable on any error or rejected active stop.
    """
    if c.exchange(0x8d,[0xfb],4)!=1 or c.query(0)!=2:
        raise IOError('Normal release requires owned UART mode')
    state=c.query(25)
    if state==2:
        # Native F7 stops a finite trajectory at its last accepted pulse
        # target. It does not release output or rebuild the position reference.
        # Never send this for a leased torque/velocity command.
        if c.exchange(0x8d,[0xf0],4)!=0:raise ValueError('Finite motion has an unexpected lease')
        if c.exchange(0xf7,[],1)!=1:raise IOError('Finite stop rejected')
    elif c.exchange(0xf6,[0],1)!=1:
        # F7 is safe for idle authorization cleanup only after confirming
        # healthy idle hold; active leased motion must use F6 or shut down.
        motion_ready(c)
        if c.exchange(0xf7,[],1)!=1:raise IOError('Idle stop rejected')
    motion_ready(c)
    if c.exchange(0x8d,[0xf0],4)!=0:raise IOError('Motion lease still active after release')


def set_shared_zero(c,cancel):
    """Request the display-only zero once, then verify foreground capture."""
    import time
    if cancel.is_set():raise MotionCancelled("Zero cancelled")
    if c.exchange(0x8e,[6],1)!=1:raise IOError("Controller rejected display zero")
    deadline=time.monotonic()+1.0
    while time.monotonic()<deadline:
        if cancel.is_set():raise MotionCancelled("Zero readback cancelled")
        status=c.exchange(0x8d,[0xe4],4)
        if status in (0x5a455231,0x5a455233):
            origin=c.exchange(0x8d,[0xe5],4)
            if c.exchange(0x8d,[0xe4],4)==status:return origin
        elif status not in (0x5a455230,0x5a455232):
            raise IOError("Invalid shared zero status")
        time.sleep(.025)
    raise IOError("Controller accepted zero but did not confirm encoder reference capture")


def parse_diagnostic(text):
    """Native diagnostic selector only; never dispatch arbitrary opcodes."""
    words=text.split()
    if len(words)!=2 or words[0].lower() not in ("8d","0x8d"):
        raise ValueError("Enter 8D followed by a two-digit hexadecimal selector")
    if len((words[1][2:] if words[1].lower().startswith("0x") else words[1]))>2:raise ValueError("Selector must be one byte")
    try:selector=int(words[1],16)
    except ValueError:raise ValueError("Selector must be hexadecimal")
    if selector not in set(range(45))|{0xe3,0xe4,0xe5,0xe7,0xe8,0xe9,0xea,0xeb,0xec,0xed,0xf0,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf9,0xfa,0xfb,0xfc,0xfd,0xfe}:
        raise ValueError("Unsupported native diagnostic selector")
    return selector

def diagnostic_read(c,text):
    selector=parse_diagnostic(text)
    value=c.exchange(0x8d,[selector],4)
    result="8D {:02X} -> 0x{:08X} ({})".format(selector,value,value)
    if hasattr(c,"_record"):c._record("MANUAL READ",b"",result,True)
    return result
