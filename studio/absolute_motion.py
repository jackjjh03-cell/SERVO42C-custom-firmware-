"""Multi-turn absolute motion through the bounded native finite scheduler."""
import time
from typing import NamedTuple, Optional
from .core.factory_motion import absolute_pulses, absolute_segment, nominal_encoder_delta, NATIVE_FINITE_MAX_PULSES
from .core.factory_studio import signed_delta48
from .controller_native import MotionCancelled

class AbsoluteMoveResult(NamedTuple):
    pulses: int
    target: int
    settled: Optional[bool]

def uart_hold_state(result,enabled,require_protection=True,armed=None,motion_states=(0,)):
    if armed is None:armed=enabled
    if not result or not result.get("verified") or result.get("warnings") or result.get("cal_busy"):return False
    d=result.get("data",{});ext=result.get("extension") or {}
    return (result.get("owner")==1 and result.get("inhibit")==int(not armed)
            and result.get("storage")==result.get("calibration")==0
            and d.get(0)==2 and (d.get(7)==1 or not require_protection and d.get(7)==0) and d.get(19)==65535
            and d.get(24)==int(enabled) and d.get(31)==int(armed)
            and (not armed or enabled or d.get(6) in (0,1))
            and d.get(25) in motion_states and d.get(26)==d.get(34)==d.get(39)==0
            and all(d.get(i)==1 for i in (35,36,37))
            and ext.get("gates")== (3 if enabled else 0) and ext.get("cal_state") in (0,4))

def uart_waiting_for_en(result):
    """Armed UART output is physically disabled by the configured L/H input."""
    return uart_hold_state(result,False,armed=True)

def execute_absolute_move(c,target,origin,expected_direction,speed,profile,cancel,read_snapshot,progress=None,telemetry=None,shared_origin=False,clock=time.monotonic,sleep=time.sleep):
    """Quantize once, dispatch exactly the intended pulses, never retry."""
    def check():
        if cancel.is_set():raise MotionCancelled("Absolute move cancelled")
    def verify_reference():
        check()
        if c.identify()!=2:raise ValueError("Select UART for absolute positioning")
        if expected_direction is not None and c.query(5)!=expected_direction:
            raise ValueError("Direction changed; no further move sent")
        if shared_origin:
            status=c.exchange(0x8d,[0xe4],4)
            if status not in (0x5a455231,0x5a455233) or c.exchange(0x8d,[0xe5],4)!=(origin&0xffffffff) or c.exchange(0x8d,[0xe4],4)!=status:
                raise ValueError("Shared position zero changed; no further move sent")
        check()
    verify_reference()
    sample=c.encoder_sample_checked(2,check) if hasattr(c,"encoder_sample_checked") else c.encoder_sample(2)
    if sample is None:raise IOError("No valid fresh encoder position")
    check();geometry=c.query(11);check();microsteps=c.query(3);check()
    initial=sample[1]
    total=absolute_pulses(target-signed_delta48(initial,origin),geometry,microsteps)
    if not total:return AbsoluteMoveResult(0,target,None)
    direction=1 if total>0 else -1
    tolerance=max(364,abs(nominal_encoder_delta(1,geometry,microsteps))+1)
    remaining=abs(total);sent=0
    while remaining:
        verify_reference()
        count=min(remaining,NATIVE_FINITE_MAX_PULSES)
        angle=absolute_segment(direction*count,geometry,microsteps)
        actual=c.start_increment(angle,speed,profile,cancel,expected_geometry=(geometry,microsteps),absolute=True)
        if actual!=count:raise IOError("Absolute command pulse count differs")
        sent+=count;remaining-=count
        if progress:progress("Absolute move: pulses dispatched",sent,abs(total))
        # Intermediate segments track cumulative displacement. The final
        # segment is assessed against the original absolute coordinate.
        expected=nominal_encoder_delta(direction*sent,geometry,microsteps) if remaining else target
        reference=initial if remaining else origin
        deadline=clock()+600;idle_since=None;settled_since=None
        while True:
            check()
            result=read_snapshot(c,cancel=cancel,monitor=True)
            d=result.get("data",{});ext=result.get("extension") or {};sample=result.get("sample")
            if (not result.get("verified") or result.get("warnings") or result.get("cal_busy")
                or result.get("owner")!=1 or result.get("inhibit")!=0 or result.get("storage")!=0 or result.get("calibration")!=0
                or d.get(0)!=2 or d.get(7)!=1 or d.get(19)!=65535 or d.get(24)!=1 or d.get(31)!=1
                or d.get(25) not in (0,2) or d.get(26)!=0 or d.get(34)!=0 or d.get(39)!=0
                or not all(d.get(i)==1 for i in (35,36,37)) or ext.get("gates")!=3
                or ext.get("cal_state") not in (0,4) or not sample
                or (d.get(11),d.get(3))!=(geometry,microsteps)
                or (expected_direction is not None and d.get(5)!=expected_direction)
                or (shared_origin and result.get("display_origin")!=(origin&0xffffffff))):
                raise IOError("Absolute sequence interrupted: controller state or reference changed; no further segment sent")
            if telemetry:telemetry(result,target)
            now=clock()
            if now>=deadline:raise IOError("Absolute segment timed out; no further segment sent")
            if d[25]==0:
                if idle_since is None:idle_since=now
                error=d.get(27)
                within=(abs(signed_delta48(sample[1],reference)-expected)<=tolerance and error is not None and abs((error+2**31)%2**32-2**31)<=tolerance)
                if within:
                    if settled_since is None:settled_since=now
                    if now-settled_since>=.15:break
                else:settled_since=None
                if now-idle_since>=3:
                    if not remaining:return AbsoluteMoveResult(sent,target,False)
                    raise IOError("Absolute segment did not reach its endpoint; no further segment sent")
            else:idle_since=settled_since=None
            sleep(.05)
    return AbsoluteMoveResult(sent,target,True)
