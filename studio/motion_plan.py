"""Offline trajectory calculations. Never transmit controller commands."""
import math
from tools.factory_core.factory_motion import plan_increment,pulses_per_revolution

CURVES=("Constant","Trapezoid","S-curve")
DESIGN_CURVES=("Trapezoid","S-curve")

def native_plan(degrees,geometry,microsteps,rate,curve,shift):
    if curve not in CURVES or type(shift) is not int or not 0<=shift<=12:
        raise ValueError("Invalid native trajectory settings")
    _,count=plan_increment(degrees,geometry,microsteps,rate)
    ppr=pulses_per_revolution(geometry,microsteps)
    direction=1 if float(degrees)>0 else -1
    if curve=="Constant":
        schedule=[rate]*(count//rate)
        if count%rate:schedule.append(count%rate)
    else:
        ramp=1<<shift
        effective=max((count+rate-1)//rate,ramp)
        denominator=effective<<8
        remainder=0;schedule=[]
        for tick in range(effective+ramp):
            weight=256
            if tick<ramp or tick>=effective:
                i=tick if tick<ramp else tick-effective
                u=((2*i+1)<<7)>>shift
                if curve=="S-curve":
                    x=min(u,256-u);y=x*x>>7
                    u=y if u<=128 else 256-y
                weight=u if tick<ramp else 256-u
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
    return {"kind":"native","points":points,"pulses":count,"schedule":schedule,"ticks":len(schedule),
            "peak":max(schedule),"revolutions":direction*count/ppr,"stride":stride}

def design_plan(distance,rpm,accel,decel,curve="Trapezoid"):
    """Ideal symmetric-shape ramps with independent peak accel/decel limits.

    S-curve uses cubic smoothstep velocity (zero acceleration at each
    ramp endpoint); its peak acceleration is 1.5 times its mean.
    Both previews integrate to the commanded distance, not a firmware packet.
    """
    if curve not in DESIGN_CURVES:raise ValueError("Invalid design curve")
    values=tuple(float(v) for v in (distance,rpm,accel,decel))
    if not all(math.isfinite(v) and v>0 for v in values):raise ValueError("Design inputs must be positive and finite")
    distance,rpm,accel,decel=values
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
        points.append((t,pos,v*60,acc*60))
    return {"kind":"design","points":points,"seconds":end,"peak":peak*60,"accel_time":ta,"decel_time":td,"cruise_time":tc,"revolutions":distance,"curve":curve}
