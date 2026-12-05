"""Inline Dashboard motion planner; calculations remain PC-side."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from . import plot_lines, theme
from . import motion_presets
from .native_timing import physical_summary,physical_points,valid_frequency,rpm_to_native,design_to_native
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
        self.native_decel=tk.StringVar(value=pages.decel.get())
        self.last_independent=None
        self.native_curve=tk.StringVar(value=pages.curve.get())
        self.preset_path=self.a.preferences_path.with_name("motion-presets.json")
        self.preset_error=None
        try:self.presets=motion_presets.load(self.preset_path)
        except (OSError,ValueError) as exc:self.presets={};self.preset_error=str(exc)
        preset_row=ttk.Frame(self.native_box);preset_row.pack(fill="x",pady=(0,4))
        ttk.Label(preset_row,text="Motion preset").pack(side="left")
        self.preset_name=tk.StringVar(value="")
        self.preset_picker=ttk.Combobox(preset_row,textvariable=self.preset_name,values=tuple(sorted(self.presets)),state="readonly",width=16)
        self.preset_picker.pack(side="left",padx=4);self.preset_picker.bind("<<ComboboxSelected>>",lambda _:self.load_preset())
        ttk.Button(preset_row,text="Defaults",command=self.default_preset).pack(side="left")
        ttk.Button(preset_row,text="Save as",command=self.save_preset).pack(side="left",padx=3)
        ttk.Button(preset_row,text="Delete",command=self.delete_preset).pack(side="left")
        self.preset_note=tk.StringVar(value="Saved locally; select then Apply to motion / jog." if not self.preset_error else "Preset file not loaded: "+self.preset_error)
        ttk.Label(self.native_box,textvariable=self.preset_note,wraplength=560).pack(anchor="w")
        row=ttk.Frame(self.native_box);row.pack(fill="x")
        ttk.Label(row,text="Curve").pack(side="left")
        pick=ttk.Combobox(row,textvariable=self.native_curve,values=CURVES,state="readonly",width=14)
        pick.pack(side="left",padx=4);pick.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.slider(self.native_box,"Distance (deg)",self.native_distance,.001,360,1)
        self.slider(self.native_box,"Rate (pulses/tick)",self.native_rate,1,127,1)
        self.slider(self.native_box,"Accel exponent",self.native_ramp,0,12,1)
        decel_row=ttk.Frame(self.native_box);decel_row.pack(fill="x",pady=2)
        ttk.Label(decel_row,text="Decel exponent",width=19).pack(side="left")
        self.decel_picker=ttk.Combobox(decel_row,textvariable=self.native_decel,values=("Same",)+tuple(str(i) for i in range(13)),state="readonly",width=9)
        self.decel_picker.pack(side="left",padx=5);self.decel_picker.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.decel_note=tk.StringVar(value="")
        ttk.Label(decel_row,textvariable=self.decel_note,wraplength=300).pack(side="left",padx=4)
        physical=ttk.LabelFrame(self.native_box,text="RPM conversion (bench-confirmed timing)",padding=4);physical.pack(fill="x",pady=3)
        self.confirmed_hz=None;self.confirmed_geometry=None;self.timing_generation=0
        self.physical_axes=tk.BooleanVar(value=False)
        self.confirmed_note=tk.StringVar(value="No confirmed timing; native controls remain available.")
        self.request_rpm=tk.StringVar(value="")
        ttk.Button(physical,text="Confirm timing",command=self.confirm_timing).pack(side="left",padx=3)
        ttk.Label(physical,text="Max RPM").pack(side="left")
        ttk.Entry(physical,textvariable=self.request_rpm,width=8).pack(side="left",padx=3)
        self.convert_button=ttk.Button(physical,text="Convert to native",command=self.convert_rpm,state="disabled");self.convert_button.pack(side="left")
        ttk.Label(self.native_box,textvariable=self.confirmed_note,wraplength=560).pack(anchor="w")
        self.physical_toggle=ttk.Checkbutton(self.native_box,text="Show confirmed seconds / RPM / RPM/s on graph",variable=self.physical_axes,command=self.draw,state="disabled")
        self.physical_toggle.pack(anchor="w")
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
        self.design_convert=ttk.Button(self.design_box,text="Convert to native draft",command=self.convert_design,state="disabled")
        self.design_convert.pack(anchor="w",pady=4)
        self.design_conversion_note=tk.StringVar(value="Confirm timing in Native preview first. Conversion uses native weighted ramp envelopes, not measured acceleration.")
        ttk.Label(self.design_box,textvariable=self.design_conversion_note,wraplength=570).pack(anchor="w")
        self.canvas=tk.Canvas(self.frame,background=theme.PLOT,height=220,highlightthickness=0)
        self.canvas.pack(fill="x",pady=5);self.canvas.bind("<Configure>",lambda _:self.draw())
        self.stats=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.stats,wraplength=570,justify="left").pack(anchor="w")
        self.timing_note=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.timing_note,wraplength=570,justify="left").pack(anchor="w")
        self.note=tk.StringVar(value="")
        ttk.Label(self.frame,textvariable=self.note,wraplength=570,justify="left").pack(anchor="w",pady=4)
        actions=ttk.Frame(self.frame);actions.pack(fill="x",pady=3)
        self.use_button=ttk.Button(actions,text="Apply to motion / jog",command=self.use_native)
        self.use_button.pack(side="left")
        self.export_button=ttk.Button(actions,text="Export preview CSV",command=self.export)
        self.export_button.pack(side="left",padx=6)
        ttk.Button(actions,text="Close planner",command=self.pages.hide_planner).pack(side="right")
        self.refresh()
    def preset_values(self):
        if any(parent is self.native_box for parent,_ in self.invalid.values()):raise ValueError("Correct invalid native planner fields first")
        values={"distance":self.native_distance.get(),"rate":self.native_rate.get(),"curve":self.native_curve.get(),"ramp":self.native_ramp.get()}
        if self.native_decel.get()!="Same":values["decel"]=int(self.native_decel.get())
        return motion_presets.validate(values)
    def set_preset(self,values):
        values=motion_presets.validate(values)
        self.native_distance.set(values["distance"]);self.native_rate.set(values["rate"])
        self.native_curve.set(values["curve"]);self.native_ramp.set(values["ramp"])
        self.native_decel.set(str(values["decel"]) if "decel" in values else "Same")
        self.refresh()
    def default_preset(self):
        self.preset_name.set("");self.set_preset(motion_presets.DEFAULT)
        self.preset_note.set("Default draft loaded; Apply to update Dashboard.")
    def load_preset(self):
        name=self.preset_name.get()
        if name in self.presets:
            self.set_preset(self.presets[name]);self.preset_note.set("Loaded "+name+"; Apply to update Dashboard.")
    def save_preset(self):
        if self.preset_error:self.preset_note.set("Repair or move the unreadable preset file before saving.");return
        try:
            values=self.preset_values()
            name=simpledialog.askstring("Save motion preset","New preset name:",parent=self.frame)
            if name is None:return
            name=motion_presets.validate_name(name,self.presets)
            updated=dict(self.presets);updated[name]=values
            motion_presets.save(self.preset_path,updated,expected=self.presets)
        except (OSError,ValueError) as exc:self.preset_note.set(str(exc));return
        self.presets=updated;self.preset_picker.configure(values=tuple(sorted(updated)));self.preset_name.set(name)
        self.preset_note.set("Saved locally: "+name+"; no controller change.")
    def delete_preset(self):
        name=self.preset_name.get()
        if self.preset_error or name not in self.presets:return
        if not messagebox.askyesno("Delete preset","Delete the local motion preset "+name+"?",parent=self.frame):return
        updated=dict(self.presets);del updated[name]
        try:motion_presets.save(self.preset_path,updated,expected=self.presets)
        except (OSError,ValueError) as exc:self.preset_note.set(str(exc));return
        self.presets=updated;self.preset_picker.configure(values=tuple(sorted(updated)));self.preset_name.set("")
        self.preset_note.set("Deleted local preset; Dashboard unchanged.")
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
    def clear_confirmed_timing(self):
        self.timing_generation+=1
        self.confirmed_hz=None;self.confirmed_geometry=None
        self.confirmed_note.set("No confirmed timing; native controls remain available.")
        self.convert_button.configure(state="disabled");self.design_convert.configure(state="disabled")
        self.physical_axes.set(False);self.physical_toggle.configure(state="disabled")
    def confirm_timing(self):
        if not self.can_apply() or self.geometry() is None:return
        original_geometry=self.geometry();generation=self.timing_generation;client=self.pages.s.client
        estimate=self.pages.s.timing.estimate
        observed="" if estimate is None else "\\nPassive estimate: {:.2f} Hz (not independently verified).".format(estimate["hz"])
        hz=simpledialog.askfloat("Confirm native timer frequency","Enter independently measured auxiliary timer frequency in Hz."+observed,parent=self.frame,minvalue=.001,maxvalue=20000)
        if hz is None:return
        if (not valid_frequency(hz) or not self.can_apply() or generation!=self.timing_generation or
                client is not self.pages.s.client or original_geometry!=self.geometry()):
            self.clear_confirmed_timing();self.confirmed_note.set("Invalid or stale timing measurement.");self.draw();return
        estimate=self.pages.s.timing.estimate
        if estimate and abs(hz-estimate["hz"])>.1*estimate["hz"]:
            self.clear_confirmed_timing();self.confirmed_note.set("Measurement differs from passive estimate by more than 10%; investigate timing first.");self.draw();return
        self.confirmed_hz=hz;self.confirmed_geometry=self.geometry()
        self.confirmed_note.set("Operator-confirmed {:.4g} Hz for this session. Conversion is command-only.".format(hz))
        self.physical_axes.set(True);self.refresh_timing();self.draw()
    def convert_rpm(self):
        if not self.can_apply() or self.confirmed_hz is None or self.geometry()!=self.confirmed_geometry:return
        try:result=rpm_to_native(self.request_rpm.get(),*self.confirmed_geometry,self.confirmed_hz)
        except ValueError as exc:self.confirmed_note.set(str(exc));return
        self.native_rate.set(result["rate"])
        self.confirmed_note.set("Native rate {} (~{:.4g} RPM ceiling). Review graph and Apply; no command sent.".format(result["rate"],result["rpm"]))
        self.refresh()
    def refresh_timing(self):
        estimate=self.pages.s.timing.estimate
        if self.confirmed_hz is not None and (self.geometry()!=self.confirmed_geometry or
                estimate and abs(self.confirmed_hz-estimate["hz"])>.1*estimate["hz"]):
            self.clear_confirmed_timing();self.draw()
        confirmed=valid_frequency(self.confirmed_hz)
        self.physical_toggle.configure(state="normal" if confirmed else "disabled")
        self.convert_button.configure(state="normal" if confirmed and self.can_apply() else "disabled")
        self.design_convert.configure(state="normal" if confirmed and self.can_apply() and self.result and self.result["kind"]=="design" else "disabled")
        if confirmed and self.result and self.result["kind"]=="native":
            summary=physical_summary(self.result,self.confirmed_hz)
            self.timing_note.set("Confirmed timing: {:.4g} Hz | Nominal command duration {:.4g} s | Peak {:.4g} RPM. Factory-scaled command, excludes interpolation/settling; not measured shaft response.".format(self.confirmed_hz,summary["seconds"],summary["peak_rpm"]))
        elif not estimate:
            self.timing_note.set("Timing not measured. A stable, operator-started UART Velocity run can provide a passive tick-rate estimate.")
        elif self.result and self.result["kind"]=="native":
            summary=physical_summary(self.result,estimate["hz"])
            self.timing_note.set("Observed timing (session, approximate): {:.1f} Hz over {:.2f} s | Command duration ~{:.3f} s | Peak ~{:.1f} RPM. Not a measured shaft speed or safety limit.".format(estimate["hz"],estimate["span"],summary["seconds"],summary["peak_rpm"]))
        else:self.timing_note.set("Observed native tick rate: {:.1f} Hz (approximate, session only).".format(estimate["hz"]))
    def refresh_if_changed(self):
        self.refresh_timing()
        if self.geometry()!=self.last_geometry or self.pages.independent_ramps()!=self.last_independent:self.refresh()
        elif self.pending is None:
            self.use_button.configure(state="normal" if self.result and self.result["kind"]=="native" and self.can_apply_native() else "disabled")
    def refresh(self):
        if self.pending is not None:
            self.frame.after_cancel(self.pending);self.pending=None
        native=self.kind.get()=="Native preview"
        selected=self.native_box if native else self.design_box
        other=self.design_box if native else self.native_box
        if other.winfo_manager():other.pack_forget()
        if not selected.winfo_manager():selected.pack(fill="x",before=self.canvas,pady=4)
        self.last_geometry=self.geometry();self.last_independent=self.pages.independent_ramps();self.result=None
        self.decel_picker.configure(state="disabled" if self.native_curve.get()=="Constant" else "readonly")
        self.decel_note.set("Executable on this controller" if self.last_independent else "Independent preview only; select Same for older firmware.")
        sign=1 if self.direction.get()=="Forward" else -1
        try:
            problems=[message for parent,message in self.invalid.values() if parent is selected]
            if problems:raise ValueError(problems[0])
            if native:
                if self.last_geometry is None:raise ValueError("Read controller geometry and microsteps for a native preview.")
                self.result=native_plan(sign*self.native_distance.get(),*self.last_geometry,
                    self.native_rate.get(),self.native_curve.get(),self.native_ramp.get(),self.down_shift())
                p=self.result
                self.stats.set("Pulse travel: {:.5g} rev | Pulses: {:,} | Duration: {:,} ticks | Peak: {} pulses/tick".format(p["revolutions"],p["pulses"],p["ticks"],p["peak"])+(" | Factory-scaled target ~{:.5g} rev".format(p["target_revolutions"]) if p["factory_scale_factor"]!=1 else ""))
                self.note.set(("Native constant-rate command pulse schedule; controller completion also waits for position consumption and native settling. " if self.native_curve.get()=="Constant" else "Exact shaped pulse schedule; accel 2^{} and decel 2^{} ticks. ".format(self.native_ramp.get(),self.down_shift()))+"This is commanded motion, not measured shaft response. Apply copies the validated settings into planned jog (one revolution maximum)."+(" Independent ramps are not supported by the connected firmware; preview only." if self.requires_independent() and not self.last_independent else ""))
            else:
                self.result=design_plan(sign*self.distance.get(),self.rpm.get(),self.accel.get(),self.decel.get(),self.design_curve.get())
                p=self.result
                self.stats.set("Time: {:.3f} s  |  Peak: {:.1f} RPM  |  Accel: {:.3f} s  |  Cruise: {:.3f} s  |  Decel: {:.3f} s".format(p["seconds"],p["peak"],p["accel_time"],p["cruise_time"],p["decel_time"]))
                self.note.set("Design only: independent peak acceleration/deceleration. "+("Smooth velocity ramps; acceleration starts and ends at zero. " if p["curve"]=="S-curve" else "Ideal linear velocity ramps. ")+"Convert to a quantized native draft after confirming timer frequency; exact pulse graph must be reviewed.")
        except (ValueError,TypeError,ArithmeticError) as exc:self.stats.set(str(exc));self.note.set("Preview unavailable.")
        self.use_button.configure(state="normal" if native and self.result is not None and self.can_apply_native() else "disabled")
        self.export_button.configure(state="normal" if self.result is not None else "disabled")
        self.refresh_timing()
        self.draw()
    def convert_design(self):
        self.refresh()
        if not self.result or self.result["kind"]!="design" or not valid_frequency(self.confirmed_hz) or not self.can_apply():return
        try:
            values=design_to_native(self.distance.get(),self.rpm.get(),self.accel.get(),self.decel.get(),self.design_curve.get(),
                                    *self.confirmed_geometry,self.confirmed_hz,self.pages.independent_ramps())
        except (ValueError,TypeError,ArithmeticError) as exc:self.design_conversion_note.set(str(exc));return
        detail="Native rate {} | accel 2^{} / decel 2^{} ticks | actual quantized peak {:.4g} RPM | {:.4g} s | factory-scaled travel {:.5g} rev (quantization error {:+.6g} rev). Weighted ramp envelopes {:.4g} / {:.4g} RPM/s, not instantaneous pulse acceleration or measured motion. Review and Apply; no command sent.".format(values["rate"],values["ramp"],values["decel"],values["peak_rpm"],values["seconds"],values["target_rev"],values["distance_error_rev"],values["accel_envelope"],values["decel_envelope"])
        self.kind.set("Native preview");self.preset_name.set("")
        self.set_preset({key:values[key] for key in ("distance","rate","curve","ramp","decel")})
        self.physical_axes.set(True);self.draw();self.preset_note.set(detail)
    def can_apply(self):
        s=self.pages.s
        return bool(s.live and s.live.get("verified") and s.live.get("extension") and s.available() and not s.hold_active and not s.live["data"].get(25))
    def down_shift(self):
        return self.native_ramp.get() if self.native_decel.get()=="Same" else int(self.native_decel.get())
    def requires_independent(self):
        return self.native_curve.get()!="Constant" and self.down_shift()!=self.native_ramp.get()
    def can_apply_native(self):
        return self.can_apply() and (not self.requires_independent() or self.pages.independent_ramps())
    def use_native(self):
        self.refresh()
        if not self.result or self.result["kind"]!="native" or not self.can_apply_native():return
        self.a.rate.set(str(self.native_rate.get()))
        self.pages.curve.set(self.native_curve.get());self.pages.ramp.set(str(self.native_ramp.get()))
        self.pages.decel.set(self.native_decel.get() if self.requires_independent() else "Same")
        self.pages.increment_unit.set("Degrees")
        self.pages.increment_units_changed()
        self.pages.increment_custom.set(True)
        self.pages.jog_distance.set(str(self.native_distance.get()))
        if self.pages.s.live["data"][0]==2 and self.a.mode_choice.get()=="UART":
            self.pages.s.motion_choice.set("Increment")
            self.a.message.set("Increment applied. Enable the motor if released, then use a direction button. No command sent.")
        else:self.a.message.set("Increment saved in Dashboard controls. Select UART before moving. No command sent.")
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
        cv=self.canvas;plot_lines.clear(cv)
        if self.result is None:return
        points=self.result["points"];native=self.result["kind"]=="native"
        if native and self.physical_axes.get() and valid_frequency(self.confirmed_hz):
            points=physical_points(self.result,self.confirmed_hz);native=False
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
            cv.create_line(l,y,r,y,fill=theme.GRID);cv.create_line(x,t,x,b,fill=theme.GRID)
            cv.create_text(l-5,y,text="{:.4g}".format(lo+(hi-lo)*f),anchor="e",fill="#b4c0ce")
            cv.create_text(x,b+7,text="{:.3g}".format(end*f),anchor="n",fill="#b4c0ce")
        cv.create_text(l,5,text=label+" / "+("native ticks" if native else "seconds"),anchor="nw",fill="#b4c0ce")
        strokes=plot_lines.Strokes(cv)
        strokes.line((n for p in points for n in xy(p)),theme.ACCENT)
        strokes.paint()
    def close(self):
        if self.pending is not None:
            self.frame.after_cancel(self.pending);self.pending=None
