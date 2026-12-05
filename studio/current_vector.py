"""Offset-corrected, host-sampled ADC vector. Display only, no motion writes."""
import math
from statistics import median
from . import plot_lines, theme

VIEW="Current vector"
SCALES=("Auto","Fixed radius")
TRAILS=("Line + points","Line","Points","Off")
BLUE=theme.ACCENT
AMBER="#f4b35f"
GREEN="#34d399"

def valid_offsets(values):
    return isinstance(values,(tuple,list)) and len(values)==2 and all(type(v) is int and 1861<=v<=2234 for v in values)

def adc_sample(value):
    return value if type(value) is int and 0<=value<=4095 else None

def sample(result):
    """Reject disabled, faulted, unverified or uninitialized feedback."""
    d=result.get("data",{});ext=result.get("extension") or {}
    offsets=result.get("vector_offsets")
    if (not result.get("verified") or result.get("warnings") or result.get("cal_busy")
        or result.get("inhibit")!=0 or result.get("storage")!=0 or result.get("calibration")!=0
        or d.get(24)!=1 or d.get(26)!=0 or d.get(39)!=0 or ext.get("gates")!=3
        or ext.get("cal_state") not in (0,4) or d.get(0) not in (0,1,2)
        or (d.get(0)!=0 and (d.get(34)!=0 or not all(d.get(i)==1 for i in (35,36,37))))
        or not valid_offsets(offsets)):
        return None,None
    a,b=adc_sample(d.get(42)),adc_sample(d.get(43))
    if a is None or b is None:return None,None
    # Same offset-minus-ADC convention as the Electrical reference readout.
    # Axes are named ADC channels, not inferred winding polarity or d/q axes.
    return offsets[0]-a,offsets[1]-b

def window(history,seconds):
    if seconds<=0:raise ValueError("Invalid vector window")
    return [r for r in history if r[0]>=history[-1][0]-seconds] if history else []

def valid(row):
    return all(v is not None and math.isfinite(v) for v in row[1:3])

def radius_for(rows,mode="Auto",fixed="512"):
    if mode=="Fixed radius":
        try:r=float(fixed)
        except (ValueError,TypeError):raise ValueError("Enter a positive radius in raw counts")
        if not math.isfinite(r) or not .001<=r<=1000000:raise ValueError("Radius must be 0.001–1,000,000 raw counts")
        return r
    if mode!="Auto":raise ValueError("Invalid vector scale")
    peak=max([16.]+[math.hypot(x,y) for _,x,y in rows if x is not None and y is not None and math.isfinite(x) and math.isfinite(y)])
    # Equal horizontal/vertical scaling, with a small margin and stable steps.
    step=10**math.floor(math.log10(peak))
    return math.ceil(peak*1.10/step*2)*step/2

def segments(rows):
    intervals=[b[0]-a[0] for a,b in zip(rows,rows[1:]) if b[0]>a[0]]
    gap=max(.05,3*median(intervals)) if len(intervals)>=3 else 2.5
    out=[];current=[]
    for row in rows:
        if not valid(row) or current and not 0<row[0]-current[-1][0]<=gap:
            if current:out.append(current);current=[]
        if valid(row):current.append(row)
    if current:out.append(current)
    return out

def readout(rows):
    if not rows or not valid(rows[-1]):
        return "Current vector · no valid live feedback","Awaiting enabled output and valid electrical offsets. No stale arrow."
    _,x,y=rows[-1]
    magnitude=math.hypot(x,y)
    angle="{:.1f}°".format(math.degrees(math.atan2(y,x))%360) if magnitude else "—"
    n=sum(valid(row) for row in rows)
    return "Current vector · ADC1 {:+g} | ADC2 {:+g} raw".format(x,y),(
        "Magnitude {:.1f} raw counts | ADC-plane angle {} | {} valid samples\n"
        "Sequential host samples, not calibrated amperes or electrical rotor angle.".format(magnitude,angle,n))

def draw(canvas,rows,scale="Auto",fixed="512",trail="Line + points",rings=True,live=True):
    canvas.trace_view=None;canvas.vector_view=None
    plot_lines.clear(canvas)
    w,h=canvas.winfo_width(),canvas.winfo_height()
    if w<140 or h<100:return
    try:limit=radius_for(rows,scale,fixed)
    except ValueError as exc:
        canvas.create_text(12,12,text=str(exc),anchor="nw",fill="#b4c0ce");return
    cx,cy=w/2,h/2
    radius=max(10,min(w/2-52,h/2-32))
    def xy(row):
        return cx+radius*row[1]/limit,cy-radius*row[2]/limit
    strokes=plot_lines.Strokes(canvas)
    for fraction in ((.25,.5,.75,1) if rings else (1,)):
        strokes.ring(cx,cy,radius*fraction,"#536477" if fraction==1 else theme.GRID)
    canvas.create_line(cx-radius,cy,cx+radius,cy,fill=BLUE)
    canvas.create_line(cx,cy-radius,cx,cy+radius,fill=AMBER)
    canvas.create_text(cx+radius+5,cy,text="+ADC1",anchor="w",fill=BLUE)
    canvas.create_text(cx-radius-5,cy,text="−ADC1",anchor="e",fill=BLUE)
    canvas.create_text(cx,cy-radius-5,text="+ADC2",anchor="s",fill=AMBER)
    canvas.create_text(cx,cy+radius+5,text="−ADC2",anchor="n",fill=AMBER)
    canvas.create_text(8,6,text="Radius {:g} raw".format(limit),anchor="nw",fill="#b4c0ce")
    def inside(row):return math.hypot(row[1],row[2])<=limit
    # Never clamp out-of-range points onto the ring (that invents samples).
    # Do not join samples over invalid intervals or points beyond the radius.
    if trail!="Off":
        for segment in segments(rows):
            run=[]
            for row in segment:
                if inside(row):run.append(row)
                else:
                    if trail in ("Line","Line + points") and len(run)>1:
                        strokes.line((v for pt in run for v in xy(pt)),"#4f8292",width=1)
                    run=[]
            if trail in ("Line","Line + points") and len(run)>1:
                strokes.line((v for pt in run for v in xy(pt)),"#4f8292",width=1)
            if trail in ("Points","Line + points"):
                # Bound Tk item count; the full sample history remains intact.
                step=max(1,len(segment)//600)
                for row in segment[::step]:
                    if inside(row):
                        x,y=xy(row);canvas.create_oval(x-1,y-1,x+1,y+1,fill="#72a9b4",outline="",tags="vector_sample")
    if rows and valid(rows[-1]) and live:
        if inside(rows[-1]):
            x,y=xy(rows[-1])
            strokes.arrow(cx,cy,x,y,GREEN,tags="vector_arrow")
            canvas.create_oval(x-3,y-3,x+3,y+3,fill=GREEN,outline="",tags="vector_arrow")
        else:canvas.create_text(w-8,6,text="Outside radius",anchor="ne",fill=AMBER)
    else:canvas.create_text(w-8,6,text="No live vector",anchor="ne",fill="#b4c0ce")
    if any(valid(r) and not inside(r) for r in rows):
        canvas.create_text(8,h-7,text="Samples outside radius omitted",anchor="sw",fill=AMBER)
    strokes.paint()
    canvas.tag_raise("vector_sample")
    canvas.tag_raise("vector_arrow")
    canvas.vector_view=(rows,cx,cy,radius,limit)

def cursor(canvas,event):
    view=getattr(canvas,"vector_view",None)
    canvas.delete("cursor")
    if not view:return
    rows,cx,cy,radius,limit=view
    if math.hypot(event.x-cx,event.y-cy)>radius:return
    choices=[r for r in rows if valid(r) and math.hypot(r[1],r[2])<=limit]
    if not choices:return
    x=(event.x-cx)*limit/radius;y=(cy-event.y)*limit/radius
    stamp,a,b=min(choices,key=lambda r:(r[1]-x)**2+(r[2]-y)**2)
    px=cx+radius*a/limit;py=cy-radius*b/limit
    canvas.create_oval(px-4,py-4,px+4,py+4,outline="#f1f5f9",tags="cursor")
    canvas.create_text(8,24,text="ADC1 {:+g} | ADC2 {:+g} | {:.2f} s ago".format(a,b,rows[-1][0]-stamp),anchor="nw",fill="#f1f5f9",tags="cursor")
