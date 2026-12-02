"""Passive host-observed UART pulse timing. No IO, no motion or timer writes."""
from collections import deque
from statistics import median
import math
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
from tools.factory_core.factory_motion import native_pulse_scale,pulses_per_revolution
from .motion_plan import native_plan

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

def design_to_native(distance_rev,rpm,accel,decel,curve,geometry,microsteps,hz,independent):
    """Translate physical design ceilings into a quantized native draft.

    Speed is bounded by the exact integer pulse rate. Accel/decel are
    bounds on the *weighted command envelope*, not instantaneous pulse
    jumps, interpolation, measured shaft acceleration or hardware limits.
    Search the supported power-of-two ramp lengths; no IO or auto-apply.
    """
    if not valid_frequency(hz) or curve not in ("Trapezoid","S-curve"):
        raise ValueError("Confirmed timing and a supported curve are required")
    if not all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in (distance_rev,rpm,accel,decel)):
        raise ValueError("Positive finite design values are required")
    if not .001<=distance_rev*360<=360 or rpm>1000:
        raise ValueError("Native design conversion supports 0.001–360 degrees and at most 1000 RPM")
    scale=native_pulse_scale(geometry,microsteps)
    ppr=pulses_per_revolution(geometry,microsteps)
    # Convert physical travel using the factory integer pulse scale, then
    # translate that exact pulse count into the existing native angle input.
    count=int((Decimal(str(distance_rev))*65536*geometry/scale).to_integral_value(rounding=ROUND_HALF_UP))
    if not 1<=count<=ppr:
        raise ValueError("Physical distance is not representable within one native revolution")
    degrees=float(Decimal(count)*360/ppr)
    unit=60*hz*scale/(geometry*65536)
    max_rate=min(127,math.floor(rpm/unit+1e-12))
    if max_rate<1:raise ValueError("Requested RPM is below one native pulse per tick")
    # Native midpoint weights and their largest increment, including
    # the boundaries at rest and full weight. No ideal cubic assumption.
    ramps=[]
    for shift in range(13):
        length=1<<shift;weights=[0]
        for i in range(length):
            u=((2*i+1)<<7)>>shift
            if curve=="S-curve":
                x=min(u,256-u);y=x*x>>7;u=y if u<=128 else 256-y
            weights.append(u)
        weights.append(256)
        ramps.append((length,sum(weights[1:-1]),max(b-a for a,b in zip(weights,weights[1:]))))
    best=None
    for rate in range(1,max_rate+1):
        needed=((count+rate-1)//rate)<<8
        for up,(nu,su,du) in enumerate(ramps):
            for down,(nd,sd,dd) in enumerate(ramps):
                if not independent and up!=down:continue
                weight=su+256*nd-sd
                cruise=max(0,(needed-weight+255)//256)
                denom=weight+256*cruise
                # Command envelope slopes from the actual native weights.
                a=count*du/denom*unit*hz
                b=count*dd/denom*unit*hz
                if a>accel or b>decel:continue
                key=(nu+nd+cruise,-rate,up+down,up,down)
                if best is None or key<best[0]:best=(key,rate,up,down,a,b)
    if best is None:raise ValueError("Requested ramp ceilings cannot be represented by the native exponents at this timing")
    _,rate,up,down,a,b=best
    plan=native_plan(degrees,geometry,microsteps,rate,curve,up,down)
    if plan["pulses"]!=count:raise ValueError("Native distance encoding changed pulse count")
    summary=physical_summary(plan,hz)
    if summary["peak_rpm"]>rpm+1e-9:raise ValueError("Quantized peak exceeds requested RPM")
    return {"distance":degrees,"rate":rate,"curve":curve,"ramp":up,"decel":down,
            "peak_rpm":summary["peak_rpm"],"seconds":summary["seconds"],"accel_envelope":a,"decel_envelope":b,
            "target_rev":plan["target_revolutions"],"distance_error_rev":plan["target_revolutions"]-distance_rev}
