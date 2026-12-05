"""Host-sampled PID trial plots and evidence, without controller I/O."""
import csv
from . import plot_lines, theme

VIEWS=("Position (deg)","Following error (deg)","Demand (raw)")
DIRECTIONS=("Forward","Reverse")

def series(trial,direction,view):
    sample=trial[direction.lower()]
    column={"Position (deg)":3,"Following error (deg)":1,"Demand (raw)":2}[view]
    scale=1 if column==2 else 360/65536
    return [(row[0],row[column]*scale) for row in sample.get("trace",())]

def export(stream,report):
    writer=csv.writer(stream)
    writer.writerow(("trial","objective","kp_raw","ki_raw","kd_raw","direction","score","target_counts","seconds_after_ack","following_error_counts","demand_raw","relative_encoder_counts"))
    for index,trial in enumerate(report["trials"],1):
        for direction in ("forward","reverse"):
            sample=trial[direction]
            for row in sample.get("trace",()):
                writer.writerow((index,report["objective"],*trial["gains"],direction,trial["score"],sample.get("target"),*row))

def draw(canvas,report,index,direction,view):
    plot_lines.clear(canvas)
    if not report:return
    w=max(200,canvas.winfo_width());h=max(100,canvas.winfo_height())
    x0,y0,x1,y1=58,22,w-14,h-28
    trials=(report["trials"][0],report["trials"][index])
    curves=[series(t,direction,view) for t in trials]
    rows=[row for curve in curves for row in curve]
    if not rows:
        canvas.create_text(w/2,h/2,text="No response samples available",fill="#aebaca");return
    end=max(.001,max(t for t,v in rows))
    target=trials[1][direction.lower()].get("target")
    target=target*360/65536 if target is not None and view=="Position (deg)" else None
    values=[v for t,v in rows]+([target] if target is not None else [])
    low=min(0,min(values));high=max(0,max(values))
    if high==low:high=low+1
    def xy(t,v):return (x0+(x1-x0)*t/end,y1-(y1-y0)*(v-low)/(high-low))
    for n in range(5):
        value=low+(high-low)*n/4
        y=xy(0,value)[1]
        canvas.create_line(x0,y,x1,y,fill=theme.GRID)
        canvas.create_text(x0-6,y,text="{:.3g}".format(value),fill="#aebaca",anchor="e")
    if target is not None:
        y=xy(0,target)[1]
        canvas.create_line(x0,y,x1,y,fill="#f4b35f",dash=(5,4))
        canvas.create_text(x1-4,y+10,text="Target {:.3g}°".format(target),anchor="e",fill="#f4b35f")
    strokes=plot_lines.Strokes(canvas)
    for curve,color in zip(curves,(theme.MUTED,theme.ACCENT)):
        strokes.line((coord for t,v in curve for coord in xy(t,v)),color)
    strokes.paint()
    canvas.create_text(x0,8,text="Baseline "+str(tuple(trials[0]["gains"])),fill=theme.MUTED,anchor="w")
    canvas.create_text(x1,8,text="Trial "+str(tuple(trials[1]["gains"])),fill=theme.ACCENT,anchor="e")
    canvas.create_text(x0,y1+12,text="0 s",fill="#aebaca",anchor="w")
    canvas.create_text(x1,y1+12,text="{:.2f} s after ACK".format(end),fill="#aebaca",anchor="e")
