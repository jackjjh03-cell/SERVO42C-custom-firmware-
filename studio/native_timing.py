"""Passive host-observed UART pulse timing. No IO, no motion or timer writes."""
from collections import deque
from statistics import median
import math
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from tools.factory_core.factory_motion import native_pulse_scale

class TimingObservation:
    def __init__(self):
        self.previous=None
        self.intervals=deque(maxlen=8)
        self.estimate=None

    def end_segment(self):
        # Keep the most recent qualified estimate for review in this session,
        # but never combine samples across starts, stops or changing rates.
        self.previous=None
        self.intervals.clear()

    def clear(self):
        self.end_segment()
        self.estimate=None

    def observe(self,stamp,counter,rate,direction):
        if (not math.isfinite(stamp) or type(counter) is not int or
            not 0<=counter<=0xffffffff or type(rate) is not int or
            not 1<=rate<=127 or direction not in (-1,1)):
            self.end_segment();return
        prev=self.previous
        self.previous=(stamp,counter,rate,direction)
        if prev is None:return
        old_time,old_counter,old_rate,old_direction=prev
        dt=stamp-old_time
        if (rate,direction)!=(old_rate,old_direction) or not .15<=dt<=3:
            self.intervals.clear();return
        delta=((counter-old_counter+0x80000000)&0xffffffff)-0x80000000
        ticks=delta*direction/rate
        if not 0<ticks/dt<=20000:
            self.intervals.clear();return
        self.intervals.append((dt,ticks))
        if len(self.intervals)<3 or sum(x[0] for x in self.intervals)<1.0:return
        rates=[ticks/dt for dt,ticks in self.intervals]
        center=median(rates)
        # Reject a stopped counter, irregular host timing, or inconsistent
        # progression. This is an estimate, never an enable/admission input.
        if center<=0 or any(abs(x-center)>.1*center for x in rates):return
        duration=sum(x[0] for x in self.intervals)
        self.estimate={"hz":sum(x[1] for x in self.intervals)/duration,
                       "intervals":len(rates),"span":duration,
                       "spread":(max(rates)-min(rates))/center}

def valid_frequency(hz):
    return type(hz) in (int,float) and math.isfinite(hz) and 0<hz<=20000

def physical_points(plan,hz):
    """Display commanded, not measured, physical units for a native preview."""
    if plan.get("kind")!="native" or not valid_frequency(hz):
        raise ValueError("A native plan and valid confirmed timer frequency are required")
    per_pulse=plan["factory_scale_factor"]/plan["ppr"]
    return [(tick/hz,position*plan["factory_scale_factor"],rate*60*hz*per_pulse,accel*60*hz*hz*per_pulse)
            for tick,position,rate,accel in plan["points"]]

def physical_summary(plan,hz):
    if plan.get("kind")!="native" or not valid_frequency(hz):
        raise ValueError("A native plan and positive observed tick rate are required")
    return {"seconds":plan["ticks"]/hz,"peak_rpm":60*hz*plan["peak"]*plan["factory_scale_factor"]/plan["ppr"]}


def rpm_to_native(requested,geometry,microsteps,confirmed_hz):
    """Convert a physical-unit draft using independently confirmed timing.
    
    Never round upward or silently clamp an out-of-range request. Result is
    a native peak rate ceiling, not a measured or guaranteed shaft speed.
    """
    scale=native_pulse_scale(geometry,microsteps)
    try:
        rpm=Decimal(str(requested))
        hz=Decimal(str(confirmed_hz))
    except (InvalidOperation,ValueError) as exc:raise ValueError("Enter valid RPM and confirmed tick frequency") from exc
    if not hz.is_finite() or not 0<hz<=20000:raise ValueError("Enter independently verified native tick frequency (Hz)")
    if not rpm.is_finite() or not 0<rpm<=1000:raise ValueError("Requested speed must be positive and at most 1000 RPM")
    step=60*hz*scale/(geometry*65536)
    maximum=min(Decimal(1000),127*step)
    if rpm<step or rpm>maximum:
        raise ValueError("Representable requested range: {:.4g}–{:.4g} RPM at this timing and geometry".format(step,maximum))
    rate=int((rpm/step).to_integral_value(rounding=ROUND_FLOOR))
    if not 1<=rate<=127:raise ValueError("Requested rate outside native range")
    return {"rate":rate,"rpm":float(step*rate),"rpm_per_step":float(step)}
