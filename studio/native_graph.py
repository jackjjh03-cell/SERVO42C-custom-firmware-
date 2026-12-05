"""Native host-sampled traces, independent of the archived protocol.

No interpolated feedback, fake load percentage or control-rate claims.
"""
from statistics import median, mean
from math import isfinite, floor, log10
from bisect import bisect_left
from .units import scale
from . import current_vector, plot_lines, theme
from .preferences import NATIVE_GRAPH_VIEWS as VIEWS

CSV_FIELDS=("elapsed_s","encoder_counts","native_position_error_counts",
            "estimated_speed_counts_s","drive_demand_raw","adc1_raw","adc2_raw",
            "electrical_phase_index","requested_absolute_encoder_target")
BLUE=theme.ACCENT;AMBER="#f4b35f"

def window(history,seconds,view,unit="Counts",lead="",origin=None,direction=1):
    if view not in VIEWS or view==current_vector.VIEW or seconds<=0:raise ValueError("Invalid time-series graph selection")
    if not history:return [],[],view
    rows=[r for r in history if r[0]>=history[-1][0]-seconds]
    if view in ("Position","Error"):
        factor=direction*float(scale(unit,lead));suffix={"Counts":"counts","Degrees":"deg","Revolutions":"rev","Millimeters":"mm","Inches":"in"}[unit]
        if view=="Position":
            reference=origin or 0
            specs=[(1,"Actual",BLUE,lambda x:(x-reference)*factor),(8,"Requested target",AMBER,lambda x:(x-reference)*factor)]
            label="Position ("+suffix+", "+("local zero" if origin is not None else "native reference")+")"
        else:specs=[(2,"Following error",AMBER,lambda x:x*factor)];label="Following error ("+suffix+")"
    elif view=="Speed":specs=[(3,"Estimated speed",BLUE,lambda x:direction*x*60/65536)];label="Speed (RPM, host estimate)"
    elif view=="Drive demand":specs=[(4,"Control demand",BLUE,float)];label="Drive demand (raw)"
    elif view=="Current feedback":specs=[(5,"ADC 1",BLUE,current_vector.adc_sample),(6,"ADC 2",AMBER,current_vector.adc_sample)];label="Current feedback (raw ADC)"
    else:specs=[(7,"Electrical phase",BLUE,float)];label="Electrical phase (0–1023)"
    series=[]
    for col,name,color,convert in specs:
        values=[]
        for r in rows:
            # A missing or non-finite measurement is not zero or a valid spike.
            value=None if r[col] is None else convert(r[col])
            values.append(value if value is not None and isfinite(value) else None)
        if any(v is not None for v in values):series.append((name,color,values))
    return rows,series,label

def segments(rows,values):
    """Do not connect absent samples or prolonged communication gaps."""
    intervals=[b[0]-a[0] for a,b in zip(rows,rows[1:]) if b[0]>a[0]]
    max_gap=max(.05,3*median(intervals)) if len(intervals)>=3 else 2.5
    result=[];current=[]
    for row,value in zip(rows,values):
        stamp=row[0]
        if value is None or not isfinite(value) or current and not 0<stamp-current[-1][0]<=max_gap:
            if current:result.append(current);current=[]
        if value is not None and isfinite(value):current.append((stamp,value))
    if current:result.append(current)
    return result

def caption(rows,series,label):
    duration=rows[-1][0]-rows[0][0] if len(rows)>1 else 0
    cadence=" · {:.1f} samples/s".format((len(rows)-1)/duration) if duration>0 else ""
    latest=[]
    for name,_,values in series:
        latest.append(name+" "+("—" if values[-1] is None else "{:.5g}".format(values[-1])))
    return label+cadence+(" · "+" | ".join(latest) if latest else " · no data")

def statistics(series):
    result=[]
    for name,_,values in series:
        valid=[v for v in values if v is not None and isfinite(v)]
        if valid:result.append((name,len(valid),min(valid),max(valid),mean(valid),max(valid)-min(valid)))
    return result

def statistics_text(series):
    return "\n".join("{}: min {:.5g} | max {:.5g} | mean {:.5g} | p-p {:.5g} (n={})".format(name,lo,hi,avg,pp,n)
        for name,n,lo,hi,avg,pp in statistics(series)) or "No samples in this window."

def nearest_sample(rows,stamp):
    if not rows or stamp<rows[0][0] or stamp>rows[-1][0]:return None
    stamps=[r[0] for r in rows]
    i=bisect_left(stamps,stamp)
    if i==0:return 0
    if i==len(rows):return i-1
    return i-1 if stamp-stamps[i-1]<=stamps[i]-stamp else i

def cursor(canvas,event):
    if getattr(canvas,"vector_view",None) is not None:return current_vector.cursor(canvas,event)
    view=getattr(canvas,"trace_view",None)
    canvas.delete("cursor")
    if view is None:return
    rows,series,start,end,left,top,w,h,lo,hi=view
    if not (left<=event.x<=left+w and top<=event.y<=top+h):return
    i=nearest_sample(rows,start+(event.x-left)*(end-start)/w)
    if i is None:return
    stamp=rows[i][0]
    x=left+w*(stamp-start)/(end-start)
    canvas.create_line(x,top,x,top+h,fill="#aebccc",dash=(3,3),tags="cursor")
    lines=["{:.3f} s from latest".format(stamp-end)]
    for name,color,values in series:
        v=values[i]
        lines.append(name+": "+("—" if v is None else "{:.6g}".format(v)))
        if v is not None and lo<=v<=hi:
            y=top+h*(hi-v)/(hi-lo)
            canvas.create_oval(x-3,y-3,x+3,y+3,fill=color,outline=color,tags="cursor")
    anchor="nw" if x<left+w/2 else "ne"
    item=canvas.create_text(x+(8 if anchor=="nw" else -8),top+8,text="\n".join(lines),anchor=anchor,fill="#f1f5f9",tags="cursor")
    bounds=canvas.bbox(item)
    if bounds:
        rect=canvas.create_rectangle(bounds[0]-5,bounds[1]-4,bounds[2]+5,bounds[3]+4,fill="#28313d",outline="#718198",tags="cursor")
        canvas.tag_lower(rect,item)

def axis_labels(lo,hi,intervals):
    """Distinct labels even when a small change sits on a large position offset."""
    step=(hi-lo)/intervals
    digits=max(0,min(12,1-floor(log10(step)))) if step>0 else 0
    return ["{:,.{}f}".format(hi-step*i,digits) for i in range(intervals+1)]


SCALE_MODES=("Auto","Include zero","Minimum span","Manual range")

def axis_limits(values,label,mode="Auto",span="",lower="",upper=""):
    """Axis values use the plotted units, not native encoder counts."""
    if mode=="Manual range":
        try:lo,hi=float(lower),float(upper)
        except (ValueError,TypeError):raise ValueError("Enter numeric Y minimum and maximum")
        if not (isfinite(lo) and isfinite(hi) and isfinite(hi-lo) and hi>lo):
            raise ValueError("Y maximum must be greater than Y minimum")
        return lo,hi
    lo,hi=min(values),max(values)
    if label.startswith("Electrical phase"):lo,hi=0,1023
    else:
        if mode=="Include zero":lo=min(lo,0);hi=max(hi,0)
        pad=max((hi-lo)*.08,1e-6 if "Position (" in label else .01)
        if hi==lo:pad=max(abs(hi)*.02,1 if "raw" in label else .01)
        lo-=pad;hi+=pad
    if mode=="Minimum span":
        try:size=float(span)
        except (ValueError,TypeError):raise ValueError("Enter a positive Y span")
        if not isfinite(size) or size<=0:raise ValueError("Enter a positive Y span")
        if hi-lo<size:
            center=lo+(hi-lo)/2
            lo,hi=center-size/2,center+size/2
        if not (isfinite(lo) and isfinite(hi) and isfinite(hi-lo) and hi>lo):
            raise ValueError("Y span outside numeric range")
    return lo,hi

def clipped_segments(segment,lo,hi):
    """Clip line geometry to the visible Y range without inventing samples."""
    if len(segment)<2:return [segment] if segment and lo<=segment[0][1]<=hi else []
    result=[];current=[]
    for (t0,v0),(t1,v1) in zip(segment,segment[1:]):
        if v0==v1:
            if not lo<=v0<=hi:
                if current:result.append(current);current=[]
                continue
            u0,u1=0.,1.
        else:
            a,b=sorted(((lo-v0)/(v1-v0),(hi-v0)/(v1-v0)))
            u0,u1=max(0.,a),min(1.,b)
            if u0>u1:
                if current:result.append(current);current=[]
                continue
        first=(t0+(t1-t0)*u0,min(hi,max(lo,v0+(v1-v0)*u0)))
        last=(t0+(t1-t0)*u1,min(hi,max(lo,v0+(v1-v0)*u1)))
        if current and current[-1]!=first:result.append(current);current=[]
        if not current:current=[first]
        current.append(last)
        if u1<1:result.append(current);current=[]
    if current:result.append(current)
    return result

def pixel_envelope(segment,start,seconds,width):
    """Reduce drawing geometry only; retain first/last and both extrema per
    horizontal pixel in time order. Caller separates gaps before reduction."""
    if len(segment)<=max(4,2*width) or seconds<=0 or width<=0:return segment
    out=[];bucket=None;indices=[];low=high=0
    for i,(stamp,value) in enumerate(segment):
        col=max(0,min(width-1,int((stamp-start)*width/seconds)))
        if col!=bucket:
            if indices:out.extend(segment[j] for j in sorted({indices[0],indices[-1],low,high}))
            bucket=col;indices=[i,i];low=high=i
        else:
            indices[-1]=i
            if value<segment[low][1]:low=i
            if value>segment[high][1]:high=i
    if indices:out.extend(segment[j] for j in sorted({indices[0],indices[-1],low,high}))
    return out

def draw(canvas,rows,series,label,seconds,scale_mode="Auto",sample_markers=False,span="",lower="",upper=""):
    canvas.trace_view=None;canvas.vector_view=None
    plot_lines.clear(canvas)
    if not rows or not series:
        canvas.create_text(12,12,text="No valid samples for "+label,fill=theme.MUTED,anchor="nw");return
    width=canvas.winfo_width();height=canvas.winfo_height()
    if width<140 or height<90:return
    top,right,bottom=25,20,28
    h=height-top-bottom
    values=[v for _,_,vs in series for v in vs if v is not None]
    try:lo,hi=axis_limits(values,label,scale_mode,span,lower,upper)
    except ValueError as exc:
        canvas.create_text(12,12,text=str(exc),fill=theme.MUTED,anchor="nw");return
    # Label precision follows the visible span, not just magnitude. Add
    # intermediate gridlines when there is enough vertical space.
    intervals=max(4,min(10,int(h/34)))
    labels=axis_labels(lo,hi,intervals)
    # Use actual font metrics rather than a fixed width that clips large counts.
    # Use the canvas Tcl interpreter directly. Python 3.8 nametofont()
    # does not accept the root keyword, and a default root is not required.
    label_width=max(int(canvas.tk.call("font","measure","TkDefaultFont",v)) for v in labels)
    left=min(width//2,max(78,label_width+14))
    w=width-left-right
    if w<40:return
    end=rows[-1][0];start=end-seconds
    canvas.trace_view=(rows,series,start,end,left,top,w,h,lo,hi)
    def xy(stamp,value):return left+w*(stamp-start)/seconds,top+h*(hi-value)/(hi-lo)
    for i,label_text in enumerate(labels):
        y=top+h*i/intervals
        canvas.create_line(left,y,left+w,y,fill=theme.GRID)
        canvas.create_text(left-6,y,text=label_text,fill=theme.MUTED,anchor="e")
    time_intervals=max(4,min(12,int(w/80)))
    for i in range(time_intervals+1):
        x=left+w*i/time_intervals
        canvas.create_line(x,top,x,top+h,fill=theme.GRID)
        canvas.create_text(x,top+h+7,text="{:.3g}s".format(-seconds+seconds*i/time_intervals),fill=theme.MUTED,anchor="n")
    if lo<0<hi:
        _,y=xy(end,0);canvas.create_line(left,y,left+w,y,fill="#718198",dash=(3,4))
    x=left
    strokes=plot_lines.Strokes(canvas)
    markers=[]
    for name,color,vs in series:
        item=canvas.create_text(x,5,text=name,fill=color,anchor="nw")
        bounds=canvas.bbox(item);x=(bounds[2]+16) if bounds else x+100
        for segment in segments(rows,vs):
            for visible in clipped_segments(segment,lo,hi):
                geometry=visible if sample_markers else pixel_envelope(visible,start,seconds,w)
                points=(v for stamp,value in geometry for v in xy(stamp,value))
                strokes.line(points,color,dash=(5,3) if name=="Requested target" else ())
            if sample_markers or len(segment)==1:
                for stamp,value in segment:
                    if lo<=value<=hi:
                        px,py=xy(stamp,value)
                        markers.append((px,py,color))
    strokes.paint()
    for px,py,color in markers:
        canvas.create_oval(px-2,py-2,px+2,py+2,fill=color,outline=color)
    if any(v<lo or v>hi for v in values):
        canvas.create_text(left+w,5,text="Outside Y range",fill="#f4b35f",anchor="ne")
