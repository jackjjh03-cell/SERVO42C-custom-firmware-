"""Offline, per-channel signed current calibration from independent bench data.

No connection, register writes, motor commands, or firmware safety limits.
A fitted slope is an estimate within the measured interval only.
"""
from dataclasses import dataclass
import math
import csv

@dataclass(frozen=True)
class Fit:
    channel: int
    milliamps_per_count: float
    offset_milliamps: float
    rms_error_milliamps: float
    max_error_milliamps: float
    lower: int
    upper: int
    samples: int

    def estimate(self,counts):
        if type(counts) is not int or not self.lower<=counts<=self.upper:
            raise ValueError("Outside calibrated ADC interval; do not extrapolate")
        return self.milliamps_per_count*counts+self.offset_milliamps

def parse_points(text):
    points=[]
    for line in text.splitlines():
        if not line.strip():continue
        parts=line.replace(","," ").split()
        if len(parts)!=2:raise ValueError("Enter signed ADC difference and independently measured signed mA per line")
        try:x=int(parts[0]);y=float(parts[1])
        except ValueError as exc:raise ValueError("Invalid measurement pair") from exc
        points.append((x,y))
    return points

def fit(channel,points):
    if type(channel) is not int or channel not in (1,2):raise ValueError("Select ADC 1 or ADC 2")
    points=list(points)
    if not 5<=len(points)<=128:raise ValueError("Enter 5–128 independently measured pairs")
    for x,y in points:
        if type(x) is not int or not -4095<=x<=4095 or not math.isfinite(y) or abs(y)>3000:
            raise ValueError("Invalid sample; signed ADC difference and measured current within ±3000 mA required")
    xs=[x for x,y in points];ys=[y for x,y in points]
    if len(set(xs))<5 or min(xs)>-50 or max(xs)<50 or not any(abs(x)<=10 and abs(y)<=50 for x,y in points):
        raise ValueError("Need at least five distinct counts, both polarities, and a measured near-zero point")
    xm=sum(xs)/len(xs);ym=sum(ys)/len(ys)
    slope=sum((x-xm)*(y-ym) for x,y in points)/sum((x-xm)**2 for x in xs)
    intercept=ym-slope*xm
    if not math.isfinite(slope) or slope<=0:
        raise ValueError("Current polarity or measurement pairing is inconsistent")
    errors=[abs(y-(slope*x+intercept)) for x,y in points]
    span=max(ys)-min(ys)
    if span<200 or abs(intercept)>max(50,.025*span) or max(errors)>max(50,.05*span):
        raise ValueError("Measurement fit is inconsistent; check independent instrumentation and sample alignment")
    return Fit(channel,slope,intercept,math.sqrt(sum(e*e for e in errors)/len(errors)),max(errors),min(xs),max(xs),len(xs))

def export(stream,channel,points,result):
    writer=csv.writer(stream)
    writer.writerow(("channel","offset_minus_adc_counts","independently_measured_mA","fitted_mA","residual_mA"))
    for x,y in points:
        estimate=result.estimate(x)
        writer.writerow((channel,x,y,estimate,y-estimate))
