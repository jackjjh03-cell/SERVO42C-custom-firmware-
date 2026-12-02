"""Motion planner UI on the UART settings page."""
import tkinter as tk
from tkinter import ttk
from .motion_plan import CURVES,DESIGN_CURVES,native_plan,design_plan

class MotionPlanner:
    def __init__(self,parent,pages):
        self.pages=pages;self.a=pages.a;self.result=None;self.last_geometry=None
        self.frame=ttk.LabelFrame(parent,text="Motion planner",padding=8)
        self.frame.pack(fill="x",pady=(12,4))
        top=ttk.Frame(self.frame);top.pack(fill="x")
        self.kind=tk.StringVar(value="Native preview")
        pick=ttk.Combobox(top,textvariable=self.kind,values=("Native preview","Design preview"),width=18,state="readonly")
        pick.pack(side="left",padx=3);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.view=tk.StringVar(value="Velocity")
        pick=ttk.Combobox(top,textvariable=self.view,values=("Velocity","Position","Acceleration"),width=15,state="readonly")
        pick.pack(side="left",padx=3);pick.bind("<<ComboboxSelected>>",lambda _:self.draw())
        self.native_box=ttk.Frame(self.frame);self.design_box=ttk.Frame(self.frame)
        self.native_distance=tk.IntVar(value=90)
        self.native_rate=tk.IntVar(value=1)
        self.native_ramp=tk.IntVar(value=6)
        self.native_curve=tk.StringVar(value="Trapezoid")
        row=ttk.Frame(self.native_box);row.pack(fill="x")
        ttk.Label(row,text="Curve").pack(side="left")
        pick=ttk.Combobox(row,textvariable=self.native_curve,values=CURVES,state="readonly",width=14)
        pick.pack(side="left",padx=4);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.slider(self.native_box,"Distance (deg)",self.native_distance,1,360,1)
        self.slider(self.native_box,"Rate (pulses/tick)",self.native_rate,1,127,1)
        self.slider(self.native_box,"Ramp exponent",self.native_ramp,0,12,1)
        self.design_curve=tk.StringVar(value="Trapezoid")
        row=ttk.Frame(self.design_box);row.pack(fill="x")
        ttk.Label(row,text="Curve").pack(side="left")
        pick=ttk.Combobox(row,textvariable=self.design_curve,values=DESIGN_CURVES,state="readonly",width=14)
        pick.pack(side="left",padx=4);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.distance=tk.DoubleVar(value=2)
        self.rpm=tk.IntVar(value=120)
        self.accel=tk.IntVar(value=240)
        self.decel=tk.IntVar(value=180)
        self.slider(self.design_box,"Travel (rev)",self.distance,.5,10,.5)
        self.slider(self.design_box,"Max speed (RPM)",self.rpm,30,600,10)
        self.slider(self.design_box,"Accel (RPM/s)",self.accel,60,1200,30)
        self.slider(self.design_box,"Decel (RPM/s)",self.decel,60,1200,30)
        self.canvas=tk.Canvas(self.frame,background="#151a21",height=220,highlightthickness=0)
        self.canvas.pack(fill="x",pady=5);self.canvas.bind("<Configure>",lambda _:self.draw())
        self.stats=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.stats,wraplength=570,justify="left").pack(anchor="w")
        self.note=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.note,wraplength=570,justify="left").pack(anchor="w",pady=4)
        self.use_button=ttk.Button(self.frame,text="Use for next move",command=self.use_native)
        self.use_button.pack(anchor="w",pady=3)
        self.pending=None;self.refresh()
    def slider(self,parent,label,var,lo,hi,step):
        row=ttk.Frame(parent);row.pack(fill="x",pady=2)
        ttk.Label(row,text=label,width=19).pack(side="left")
        # Scale uses a separate floating variable; the actual model inputs
        # are quantized once, with exact native integer values.
        display=tk.StringVar(value="{:g}".format(var.get()))
        slider_var=tk.DoubleVar(value=var.get())
        def change(value):
            n=min(hi,max(lo,lo+round((float(value)-lo)/step)*step))
            var.set(n);display.set("{:g}".format(n))
            if hasattr(self,"pending"):
                if self.pending is not None:self.frame.after_cancel(self.pending)
                self.pending=self.frame.after(45,self.refresh)
        ttk.Scale(row,from_=lo,to=hi,variable=slider_var,command=change).pack(side="left",fill="x",expand=True,padx=5)
        ttk.Label(row,textvariable=display,width=7).pack(side="right")
        var.trace_add("write",lambda *_:display.set("{:g}".format(var.get())))
    def geometry(self):
        live=self.pages.s.live
        if not live or not live.get("verified"):return None
        return (live["data"].get(11),self.pages.s.full.get(3))
    def refresh_if_changed(self):
        if self.geometry()!=self.last_geometry:self.refresh()
    def refresh(self):
        if self.pending is not None:
            self.frame.after_cancel(self.pending);self.pending=None
        native=self.kind.get()=="Native preview"
        selected=self.native_box if native else self.design_box
        other=self.design_box if native else self.native_box
        if other.winfo_manager():other.pack_forget()
        if not selected.winfo_manager():selected.pack(fill="x",before=self.canvas,pady=4)
        self.last_geometry=self.geometry();self.result=None
        try:
            if native:
                if self.last_geometry is None:raise ValueError("Read controller geometry and microsteps for a native preview.")
                self.result=native_plan(self.native_distance.get(),*self.last_geometry,
                    self.native_rate.get(),self.native_curve.get(),self.native_ramp.get())
                p=self.result
                self.stats.set("Travel: {:.5g} rev  |  Pulses: {:,}  |  Duration: {:,} ticks  |  Peak: {} pulses/tick".format(p["revolutions"],p["pulses"],p["ticks"],p["peak"]))
                self.note.set("Exact finite pulse schedule; one revolution maximum. Shared ramp = 2^{} ticks (shaped curves). Timing is in native ticks, not verified seconds. Acceleration shows averaged pulse-rate differences. Use copies rate/curve/ramp only.".format(self.native_ramp.get()))
            else:
                self.result=design_plan(self.distance.get(),self.rpm.get(),self.accel.get(),self.decel.get(),self.design_curve.get())
                p=self.result
                self.stats.set("Time: {:.3f} s  |  Peak: {:.1f} RPM  |  Accel: {:.3f} s  |  Cruise: {:.3f} s  |  Decel: {:.3f} s".format(p["seconds"],p["peak"],p["accel_time"],p["cruise_time"],p["decel_time"]))
                self.note.set("Design only: independent peak acceleration/deceleration. "+("Smooth velocity ramps; acceleration starts and ends at zero. " if p["curve"]=="S-curve" else "Ideal linear velocity ramps. ")+"Not transferable to current firmware.")
        except (ValueError,TypeError,ArithmeticError) as exc:self.stats.set(str(exc));self.note.set("Preview unavailable.")
        self.use_button.configure(state="normal" if native and self.result is not None else "disabled")
        self.draw()
    def use_native(self):
        self.refresh()
        if not self.result or self.result["kind"]!="native":return
        self.a.rate.set(str(self.native_rate.get()))
        self.pages.curve.set(self.native_curve.get());self.pages.ramp.set(str(self.native_ramp.get()))
        self.a.message.set("Motion settings copied to Dashboard. The next explicit finite move verifies and applies the curve; no command sent.")
        self.pages.s.controls()
    def draw(self):
        cv=self.canvas;cv.delete("all")
        if self.result is None:return
        points=self.result["points"];native=self.result["kind"]=="native"
        idx={"Position":1,"Velocity":2,"Acceleration":3}[self.view.get()]
        label={1:"Position (rev)",2:"Velocity ("+("pulses/tick" if native else "RPM")+")",
               3:"Acceleration ("+("pulse-rate change/tick" if native else "RPM/s")+")"}[idx]
        width=cv.winfo_width();height=cv.winfo_height()
        if width<160 or height<100:return
        l,t,r,b=64,25,width-16,height-26
        end=points[-1][0];lo=min(0,min(p[idx] for p in points));hi=max(0,max(p[idx] for p in points))
        if hi==lo:hi=lo+1
        pad=(hi-lo)*.06;lo-=pad;hi+=pad
        def xy(p):return (l+(r-l)*p[0]/end,b-(b-t)*(p[idx]-lo)/(hi-lo))
        for i in range(5):
            f=i/4;x=l+(r-l)*f;y=b-(b-t)*f
            cv.create_line(l,y,r,y,fill="#303844");cv.create_line(x,t,x,b,fill="#303844")
            cv.create_text(l-5,y,text="{:.4g}".format(lo+(hi-lo)*f),anchor="e",fill="#b4c0ce")
            cv.create_text(x,b+7,text="{:.3g}".format(end*f),anchor="n",fill="#b4c0ce")
        cv.create_text(l,5,text=label+" / "+("native ticks" if native else "seconds"),anchor="nw",fill="#b4c0ce")
        coords=[n for p in points for n in xy(p)]
        cv.create_line(*coords,fill="#66bdf7",width=2)
    def close(self):
        if self.pending is not None:
            self.frame.after_cancel(self.pending);self.pending=None
