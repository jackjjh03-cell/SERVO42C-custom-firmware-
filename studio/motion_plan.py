"""Offline trajectory calculations. Never transmit controller commands."""
import math
import csv
from tools.factory_core.factory_motion import plan_increment,pulses_per_revolution,native_pulse_scale

CURVES=("Constant","Trapezoid","S-curve")
DESIGN_CURVES=("Trapezoid","S-curve")

def native_plan(degrees,geometry,microsteps,rate,curve,shift,down_shift=None):
    if down_shift is None:down_shift=shift
    if type(down_shift) is not int or not 0<=down_shift<=12:raise ValueError("Invalid deceleration exponent")
    if curve not in CURVES or type(shift) is not int or not 0<=shift<=12:
        raise ValueError("Invalid native trajectory settings")
    _,count=plan_increment(degrees,geometry,microsteps,rate)
    ppr=pulses_per_revolution(geometry,microsteps)
    direction=1 if float(degrees)>0 else -1
    if curve=="Constant":
        schedule=[rate]*(count//rate)
        if count%rate:schedule.append(count%rate)
    else:
        up,down=1<<shift,1<<down_shift
        def ascending(n,exponent):return (n<<7)-(n//2 if exponent>=8 else 0)
        ramps=ascending(up,shift)+(down<<8)-ascending(down,down_shift)
        needed=((count+rate-1)//rate)<<8
        cruise=max(0,(needed-ramps+255)//256)
        cruise_end=up+cruise
        denominator=ramps+(cruise<<8)
        remainder=0;schedule=[]
        for tick in range(cruise_end+down):
            weight=256
            if tick<up or tick>=cruise_end:
                rising=tick<up
                i=tick if rising else tick-cruise_end
                exponent=shift if rising else down_shift
                u=((2*i+1)<<7)>>exponent
                if curve=="S-curve":
                    x=min(u,256-u);y=x*x>>7
                    u=y if u<=128 else 256-y
                weight=u if rising else 256-u
            pulses,remainder=divmod(remainder+count*weight,denominator)
            schedule.append(pulses)
    if sum(schedule)!=count or max(schedule)>rate:raise ValueError("Native pulse schedule failed validation")
    # Aggregate display samples, not the native pulse schedule. Preserve
    # exact final position and calculate peak from the full tick sequence.
    stride=max(1,(len(schedule)+499)//500);points=[(0,0.,0.,0.)]
    total=0;previous=0.
    for i in range(0,len(schedule),stride):
        chunk=schedule[i:i+stride];total+=sum(chunk)
        speed=direction*sum(chunk)/len(chunk)
        points.append((i+len(chunk),direction*total/ppr,speed,(speed-previous)/len(chunk)))
        previous=speed
    points.append((len(schedule)+1,direction*total/ppr,0.,-previous))
    # Keep pulse-domain preview/export and packet encoding unchanged.
    # Physical-axis view accounts for the integer scaling in the native ISR.
    scale=native_pulse_scale(geometry,microsteps)
    factor=scale*microsteps/8192
    return {"kind":"native","points":points,"pulses":count,"schedule":schedule,"ticks":len(schedule),
            "peak":max(schedule),"revolutions":direction*count/ppr,"stride":stride,"ppr":ppr,"direction":direction,
            "factory_scale_factor":factor,"target_revolutions":direction*count/ppr*factor}

def design_plan(distance,rpm,accel,decel,curve="Trapezoid"):
    """Ideal symmetric-shape ramps with independent peak accel/decel limits.

    S-curve uses cubic smoothstep velocity (zero acceleration at each
    ramp endpoint); its peak acceleration is 1.5 times its mean.
    Both previews integrate to the commanded distance, not a firmware packet.
    """
    if curve not in DESIGN_CURVES:raise ValueError("Invalid design curve")
    values=tuple(float(v) for v in (distance,rpm,accel,decel))
    if not all(math.isfinite(v) for v in values) or values[0]==0 or any(v<=0 for v in values[1:]):
        raise ValueError("Design travel must be nonzero; speed and ramps must be positive and finite")
    distance,rpm,accel,decel=values
    direction=1 if distance>0 else -1
    distance=abs(distance)
    if distance>100 or rpm>10000 or accel>100000 or decel>100000:
        raise ValueError("Design input exceeds preview limits")
    a=accel/60;d=decel/60
    factor=1.5 if curve=="S-curve" else 1.0
    peak=min(rpm/60,math.sqrt(2*distance/(factor*(1/a+1/d))))
    ta=factor*peak/a;td=factor*peak/d
    tc=max(0,(distance-.5*peak*(ta+td))/peak)
    end=ta+tc+td
    points=[]
    # Include segment boundaries so very short ramps remain visible.
    times=sorted(set([0,ta/2,ta,ta+tc,ta+tc+td/2,end]+[end*i/240 for i in range(241)]))
    for t in times:
        if t<ta:
            if curve=="S-curve":
                u=t/ta
                pos=peak*ta*(u**3-.5*u**4)
                v=peak*(3*u*u-2*u**3)
                acc=peak/ta*6*u*(1-u)
            else:pos=.5*a*t*t;v=a*t;acc=a
        elif t<ta+tc:pos=.5*peak*ta+peak*(t-ta);v=peak;acc=0.
        elif t<end:
            q=t-ta-tc
            if curve=="S-curve":
                u=min(1.,max(0.,q/td))
                pos=.5*peak*ta+peak*tc+peak*td*(u-u**3+.5*u**4)
                v=peak*(1-3*u*u+2*u**3)
                acc=-peak/td*6*u*(1-u)
            else:pos=.5*peak*ta+peak*tc+peak*q-.5*d*q*q;v=max(0.,peak-d*q);acc=-d
        else:pos=distance;v=0.;acc=0.
        points.append((t,direction*pos,direction*v*60,direction*acc*60))
    return {"kind":"design","points":points,"seconds":end,"peak":peak*60,"accel_time":ta,"decel_time":td,"cruise_time":tc,"revolutions":direction*distance,"curve":curve}


def parse_control(text,low,high,integer=False):
    """Validate typed values without silently rounding or clamping them."""
    try:value=float(text)
    except (TypeError,ValueError) as exc:raise ValueError("Enter a number") from exc
    if not math.isfinite(value) or not low<=value<=high:
        raise ValueError("Enter a value from {:g} to {:g}".format(low,high))
    if integer and not value.is_integer():raise ValueError("Enter a whole number")
    return int(value) if integer else value


def export_preview(stream,plan):
    """Export planned commands, not measured telemetry. Native rows are exact ticks."""
    writer=csv.writer(stream)
    if plan["kind"]=="native":
        writer.writerow(("native_tick","commanded_position_rev","signed_pulses_this_tick","pulse_rate_change_per_tick"))
        writer.writerow((0,0,0,0))
        total=previous=0
        for tick,count in enumerate(plan["schedule"],1):
            count*=plan["direction"]
            total+=count
            writer.writerow((tick,total/plan["ppr"],count,count-previous))
            previous=count
        # The terminal zero represents rest after the last scheduled tick.
        writer.writerow((len(plan["schedule"])+1,total/plan["ppr"],0,-previous))
    elif plan["kind"]=="design":
        writer.writerow(("time_s","commanded_position_rev","commanded_velocity_rpm","commanded_acceleration_rpm_per_s"))
        writer.writerows(plan["points"])
    else:raise ValueError("Unknown preview model")
