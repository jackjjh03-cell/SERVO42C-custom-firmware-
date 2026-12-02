"""Native host-sampled traces, independent of the archived protocol.

No interpolated feedback, fake load percentage or control-rate claims.
"""
from statistics import median
from .units import scale
from .preferences import NATIVE_GRAPH_VIEWS as VIEWS

CSV_FIELDS=("elapsed_s","encoder_counts","native_position_error_counts",
            "estimated_speed_counts_s","drive_demand_raw","adc1_raw","adc2_raw",
            "electrical_phase_index","requested_absolute_encoder_target")
BLUE="#66bdf7";AMBER="#f4b35f"

def window(history,seconds,view,unit="Counts",lead="",origin=None):
    if view not in VIEWS or seconds<=0:raise ValueError("Invalid graph selection")
    if not history:return [],[],view
    rows=[r for r in history if r[0]>=history[-1][0]-seconds]
    if view in ("Position","Error"):
        factor=float(scale(unit,lead));suffix={"Counts":"counts","Degrees":"deg","Revolutions":"rev","Millimeters":"mm","Inches":"in"}[unit]
        if view=="Position":
            reference=origin or 0
            specs=[(1,"Actual",BLUE,lambda x:(x-reference)*factor),(8,"Requested target",AMBER,lambda x:(x-reference)*factor)]
            label="Position ("+suffix+", "+("local zero" if origin is not None else "native reference")+")"
        else:specs=[(2,"Following error",AMBER,lambda x:x*factor)];label="Following error ("+suffix+")"
    elif view=="Speed":specs=[(3,"Estimated speed",BLUE,lambda x:x*60/65536)];label="Speed (RPM, host estimate)"
    elif view=="Drive demand":specs=[(4,"Control demand",BLUE,float)];label="Drive demand (raw)"
    elif view=="Current feedback":specs=[(5,"ADC 1",BLUE,float),(6,"ADC 2",AMBER,float)];label="Current feedback (raw ADC)"
    else:specs=[(7,"Electrical phase",BLUE,float)];label="Electrical phase (0–1023)"
    series=[]
    for col,name,color,convert in specs:
        values=[None if r[col] is None else convert(r[col]) for r in rows]
        if any(v is not None for v in values):series.append((name,color,values))
    return rows,series,label

def segments(rows,values):
    """Do not connect absent samples or prolonged communication gaps."""
    intervals=[b[0]-a[0] for a,b in zip(rows,rows[1:]) if b[0]>a[0]]
    max_gap=max(2.5,3*median(intervals)) if intervals else 2.5
    result=[];current=[]
    for row,value in zip(rows,values):
        stamp=row[0]
        if value is None or current and stamp-current[-1][0]>max_gap:
            if current:result.append(current);current=[]
        if value is not None:current.append((stamp,value))
    if current:result.append(current)
    return result

def caption(rows,series,label):
    duration=rows[-1][0]-rows[0][0] if len(rows)>1 else 0
    cadence=" · {:.1f} samples/s".format((len(rows)-1)/duration) if duration>0 else ""
    latest=[]
    for name,_,values in series:
        latest.append(name+" "+("—" if values[-1] is None else "{:.5g}".format(values[-1])))
    return label+cadence+(" · "+" | ".join(latest) if latest else " · no data")

def draw(canvas,rows,series,label,seconds):
    canvas.delete("all")
    if not rows or not series:
        canvas.create_text(12,12,text="No valid samples for "+label,fill="#b4c0ce",anchor="nw");return
    width=canvas.winfo_width();height=canvas.winfo_height()
    if width<140 or height<90:return
    left,top,right,bottom=78,25,20,28
    w=width-left-right;h=height-top-bottom
    values=[v for _,_,vs in series for v in vs if v is not None]
    lo,hi=min(values),max(values)
    if label.startswith("Electrical phase"):lo,hi=0,1023
    else:
        if label.startswith(("Speed","Following error","Drive demand")):lo=min(lo,0);hi=max(hi,0)
        pad=max((hi-lo)*.08,1e-6 if "Position (" in label else .01)
        if hi==lo:pad=max(abs(hi)*.02,1 if "raw" in label else .01)
        lo-=pad;hi+=pad
    end=rows[-1][0];start=end-seconds
    def xy(stamp,value):return left+w*(stamp-start)/seconds,top+h*(hi-value)/(hi-lo)
    for i in range(5):
        y=top+h*i/4;value=hi-(hi-lo)*i/4
        canvas.create_line(left,y,left+w,y,fill="#303844")
        canvas.create_text(left-6,y,text="{:.5g}".format(value),fill="#b4c0ce",anchor="e")
        x=left+w*i/4
        canvas.create_line(x,top,x,top+h,fill="#303844")
        canvas.create_text(x,top+h+7,text="{:g}s".format(-seconds+seconds*i/4),fill="#b4c0ce",anchor="n")
    if lo<0<hi:
        _,y=xy(end,0);canvas.create_line(left,y,left+w,y,fill="#718198",dash=(3,4))
    x=left
    for name,color,vs in series:
        item=canvas.create_text(x,5,text=name,fill=color,anchor="nw")
        bounds=canvas.bbox(item);x=(bounds[2]+16) if bounds else x+100
        for segment in segments(rows,vs):
            points=[v for stamp,value in segment for v in xy(stamp,value)]
            if len(points)>=4:canvas.create_line(*points,fill=color,width=2,dash=(5,3) if name=="Requested target" else ())
            else:
                px,py=points;canvas.create_oval(px-2,py-2,px+2,py+2,fill=color,outline=color)
