"""Passive host-observed UART pulse timing. No IO, no motion or timer writes."""
from collections import deque
from statistics import median
import math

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

def physical_summary(plan,hz):
    if plan.get("kind")!="native" or not math.isfinite(hz) or not 0<hz<=20000:
        raise ValueError("A native plan and positive observed tick rate are required")
    return {"seconds":plan["ticks"]/hz,"peak_rpm":60*hz*plan["peak"]/plan["ppr"]}
