"""Inline Dashboard motion planner; calculations remain PC-side."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from .motion_plan import CURVES,DESIGN_CURVES,native_plan,design_plan,parse_control,export_preview

class MotionPlanner:
    def __init__(self,parent,pages):
        self.pages=pages;self.a=pages.a;self.result=None;self.last_geometry=None
        self.inputs={};self.invalid={};self.pending=None
        self.frame=ttk.LabelFrame(parent,text="Motion planner",padding=8)
        self.frame.pack(fill="x",pady=(12,4))
        top=ttk.Frame(self.frame);top.pack(fill="x")
        self.kind=tk.StringVar(value="Native preview")
        pick=ttk.Combobox(top,textvariable=self.kind,values=("Native preview","Design preview"),width=18,state="readonly")
        pick.pack(side="left",padx=3);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.view=tk.StringVar(value="Velocity")
        pick=ttk.Combobox(top,textvariable=self.view,values=("Velocity","Position","Acceleration"),width=15,state="readonly")
        pick.pack(side="left",padx=3);pick.bind("<<ComboboxSelected>>",lambda _:self.draw())
        self.direction=tk.StringVar(value="Forward")
        pick=ttk.Combobox(top,textvariable=self.direction,values=("Forward","Reverse"),width=10,state="readonly")
        pick.pack(side="left",padx=3);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.native_box=ttk.Frame(self.frame);self.design_box=ttk.Frame(self.frame)
        self.native_distance=tk.DoubleVar(value=float(pages.jog_distance.get()))
        self.native_rate=tk.IntVar(value=int(pages.speed.get()))
        self.native_ramp=tk.IntVar(value=int(pages.ramp.get()))
        self.native_curve=tk.StringVar(value=pages.curve.get())
        row=ttk.Frame(self.native_box);row.pack(fill="x")
        ttk.Label(row,text="Curve").pack(side="left")
        pick=ttk.Combobox(row,textvariable=self.native_curve,values=CURVES,state="readonly",width=14)
        pick.pack(side="left",padx=4);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.slider(self.native_box,"Distance (deg)",self.native_distance,.001,360,1)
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
        self.slider(self.design_box,"Travel (rev)",self.distance,.001,10,.5)
        self.slider(self.design_box,"Max speed (RPM)",self.rpm,1,600,10)
        self.slider(self.design_box,"Accel (RPM/s)",self.accel,1,1200,30)
        self.slider(self.design_box,"Decel (RPM/s)",self.decel,1,1200,30)
        self.canvas=tk.Canvas(self.frame,background="#151a21",height=220,highlightthickness=0)
        self.canvas.pack(fill="x",pady=5);self.canvas.bind("<Configure>",lambda _:self.draw())
        self.stats=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.stats,wraplength=570,justify="left").pack(anchor="w")
        self.note=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.note,wraplength=570,justify="left").pack(anchor="w",pady=4)
        actions=ttk.Frame(self.frame);actions.pack(fill="x",pady=3)
        self.use_button=ttk.Button(actions,text="Apply to motion / jog",command=self.use_native)
        self.use_button.pack(side="left")
        self.export_button=ttk.Button(actions,text="Export preview CSV",command=self.export)
        self.export_button.pack(side="left",padx=6)
        ttk.Button(actions,text="Close planner",command=self.pages.hide_planner).pack(side="right")
        self.refresh()
    def schedule_refresh(self):
        if self.pending is not None:self.frame.after_cancel(self.pending)
        self.pending=self.frame.after(45,self.refresh)
    def slider(self,parent,label,var,lo,hi,step):
        row=ttk.Frame(parent);row.pack(fill="x",pady=2)
        ttk.Label(row,text=label,width=19).pack(side="left")
        display=tk.StringVar(value="{:g}".format(var.get()))
        slider_var=tk.DoubleVar(value=var.get())
        integer=isinstance(var,tk.IntVar)
        updating=[False]
        entry=ttk.Entry(row,textvariable=display,width=9)
        self.inputs[label]=(display,entry)
        def change(value):
            n=min(hi,max(lo,round(float(value)/step)*step))
            var.set(int(n) if integer else n)
        def sync(*_):
            if updating[0]:return
            updating[0]=True
            try:
                display.set("{:g}".format(var.get()));slider_var.set(var.get())
                self.invalid.pop(label,None);entry.configure(style="TEntry")
            finally:updating[0]=False
            self.schedule_refresh()
        def typed(*_):
            if updating[0]:return
            updating[0]=True
            try:
                value=parse_control(display.get(),lo,hi,integer)
                var.set(value);slider_var.set(value)
                self.invalid.pop(label,None);entry.configure(style="TEntry")
            except ValueError as exc:
                self.invalid[label]=(parent,label+": "+str(exc))
                entry.configure(style="Invalid.TEntry")
            finally:updating[0]=False
            # Disable actions immediately, before the debounced redraw.
            if hasattr(self,"use_button"):
                self.use_button.configure(state="disabled");self.export_button.configure(state="disabled")
            self.schedule_refresh()
        ttk.Scale(row,from_=lo,to=hi,variable=slider_var,command=change).pack(side="left",fill="x",expand=True,padx=5)
        entry.pack(side="right")
        var.trace_add("write",sync);display.trace_add("write",typed)
    def geometry(self):
        live=self.pages.s.live
        if not live or not live.get("verified"):return None
        return (live["data"].get(11),self.pages.s.full.get(3))
    def refresh_if_changed(self):
        if self.geometry()!=self.last_geometry:self.refresh()
        elif self.pending is None:
            self.use_button.configure(state="normal" if self.result and self.result["kind"]=="native" and self.can_apply() else "disabled")
    def refresh(self):
        if self.pending is not None:
            self.frame.after_cancel(self.pending);self.pending=None
        native=self.kind.get()=="Native preview"
        selected=self.native_box if native else self.design_box
        other=self.design_box if native else self.native_box
        if other.winfo_manager():other.pack_forget()
        if not selected.winfo_manager():selected.pack(fill="x",before=self.canvas,pady=4)
        self.last_geometry=self.geometry();self.result=None
        sign=1 if self.direction.get()=="Forward" else -1
        try:
            problems=[message for parent,message in self.invalid.values() if parent is selected]
            if problems:raise ValueError(problems[0])
            if native:
                if self.last_geometry is None:raise ValueError("Read controller geometry and microsteps for a native preview.")
                self.result=native_plan(sign*self.native_distance.get(),*self.last_geometry,
                    self.native_rate.get(),self.native_curve.get(),self.native_ramp.get())
                p=self.result
                self.stats.set("Travel: {:.5g} rev  |  Pulses: {:,}  |  Duration: {:,} ticks  |  Peak: {} pulses/tick".format(p["revolutions"],p["pulses"],p["ticks"],p["peak"]))
                self.note.set(("Native constant-rate command; final timing depends on the factory completion path. " if self.native_curve.get()=="Constant" else "Exact shaped command pulse schedule; shared ramp = 2^{} ticks. ".format(self.native_ramp.get()))+"This is commanded motion, not measured shaft response. Timing is in native ticks, not verified seconds. Apply copies distance, rate, curve and ramp into planned jog (one revolution maximum).")
            else:
                self.result=design_plan(sign*self.distance.get(),self.rpm.get(),self.accel.get(),self.decel.get(),self.design_curve.get())
                p=self.result
                self.stats.set("Time: {:.3f} s  |  Peak: {:.1f} RPM  |  Accel: {:.3f} s  |  Cruise: {:.3f} s  |  Decel: {:.3f} s".format(p["seconds"],p["peak"],p["accel_time"],p["cruise_time"],p["decel_time"]))
                self.note.set("Design only: independent peak acceleration/deceleration. "+("Smooth velocity ramps; acceleration starts and ends at zero. " if p["curve"]=="S-curve" else "Ideal linear velocity ramps. ")+"Not transferable to current firmware.")
        except (ValueError,TypeError,ArithmeticError) as exc:self.stats.set(str(exc));self.note.set("Preview unavailable.")
        self.use_button.configure(state="normal" if native and self.result is not None and self.can_apply() else "disabled")
        self.export_button.configure(state="normal" if self.result is not None else "disabled")
        self.draw()
    def can_apply(self):
        s=self.pages.s
        return bool(s.live and s.live.get("verified") and s.live.get("extension") and s.available() and not s.hold_active and not s.live["data"].get(25))
    def use_native(self):
        self.refresh()
        if not self.result or self.result["kind"]!="native" or not self.can_apply():return
        self.a.rate.set(str(self.native_rate.get()))
        self.pages.curve.set(self.native_curve.get());self.pages.ramp.set(str(self.native_ramp.get()))
        self.pages.jog_distance.set(str(self.native_distance.get()))
        self.pages.jog_kind.set("Planned distance")
        if self.pages.s.live["data"][0]==2 and self.a.mode_choice.get()=="UART":
            self.pages.s.motion_choice.set("Jog")
            self.a.message.set("Planned jog applied. Hold motor if released, then use Forward or Reverse. No command sent.")
        else:self.a.message.set("Planned jog saved in Dashboard controls. Explicitly select UART before moving. No command sent.")
        self.pages.hide_planner()
        self.pages.s.controls()
    def export(self):
        self.refresh()
        if self.result is None:return
        path=filedialog.asksaveasfilename(parent=self.frame,defaultextension=".csv",filetypes=[("CSV files","*.csv")])
        if not path:return
        try:
            with open(path,"w",encoding="utf-8",newline="") as stream:export_preview(stream,self.result)
        except (OSError,ValueError) as exc:messagebox.showerror("Export preview",str(exc),parent=self.frame)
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
