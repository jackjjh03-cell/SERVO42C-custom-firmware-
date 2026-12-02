"""Native R02 pages within the original Studio notebook.

Native factory settings persist immediately. Never translate Q9 gains into the
archived MOTOR Q12 configuration or manufacture unsupported fault data.
"""
import csv
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from tools.factory_core.factory_studio import SETTINGS,TUNING,configuration_values,validate_configuration,profile_text,parse_profile,FIELDS,show
from tools.factory_core.factory_tuning import PROFILES,run_trials

class NativePages:
    def __init__(self,session):
        self.s=session;self.a=session.app
        self.frames={};self.fields={};self.editors=[];self.writes=[];self.baseline=None;self.recommendation=None
        self.speed=self.a.rate;self.speed.set("1");self.curve=tk.StringVar(value="Trapezoid");self.ramp=tk.StringVar(value="6")
        self.profile_info=tk.StringVar(value="Motion uses native pulses per auxiliary tick; RPM depends on microsteps and actual timing.")
        self.cal_info=tk.StringVar(value="Calibration not inspected")
        self.phase_info=tk.StringVar(value="No native phase feedback")
        self.trial_info=tk.StringVar(value="No native tuning trial")
        self.details=tk.StringVar(value="Waiting for native data")
        a=self.a
        self.original_graph_caption=a.graph_caption.get()
        # Native labels in the existing dashboard, restoring the archived UI
        # unchanged when the R02 session closes.
        self.old_labels=[]
        for child in a.increment_row.winfo_children():
            if isinstance(child,ttk.Label) and child.cget('text') in ('Hold speed (RPM)','Hold: press and release   Steps: click once'):
                self.old_labels.append((child,child.cget('text')))
                child.configure(text='Speed (pulses/tick)' if child.cget('text')=='Hold speed (RPM)' else '')
        self.motion_row=ttk.Frame(a.dashboard_motion)
        self.motion_label=ttk.Label(self.motion_row,text='Lease (native ticks)');self.motion_label.pack(side='left')
        self.lease_entry=ttk.Entry(self.motion_row,textvariable=a.lease,width=7);self.lease_entry.pack(side='left',padx=4)
        self.torque_label=ttk.Label(self.motion_row,text='Raw demand (1–1000)')
        self.torque_entry=ttk.Entry(self.motion_row,textvariable=a.torque,width=7)
        a.lease.set('100');a.torque.set('100')
        # Put the native controls in the same sidebar and main notebook,
        # not an overlay replacing the original Studio.
        for name in ("Motor setup","PID tuning","Calibration","Response trace","Phase feedback","Diagnostics"):
            frame=ttk.Frame(a.workspace_book,padding=12);a.workspace_book.add(frame,text="R02 "+name)
            self.frames[name]=frame
        setup=self.frames["Motor setup"]
        ttk.Label(setup,text="Native motor configuration",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(setup,text="Settings load on connect. Apply & save writes factory flash; Disable first. Values are native raw units.",wraplength=680).pack(anchor="w",pady=4)
        scroll=ttk.Frame(setup);scroll.pack(fill="both",expand=True)
        canvas=tk.Canvas(scroll,background="#20252d",highlightthickness=0);bar=ttk.Scrollbar(scroll,orient="vertical",command=canvas.yview)
        bar.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True);canvas.configure(yscrollcommand=bar.set)
        inner=ttk.Frame(canvas);win=canvas.create_window((0,0),window=inner,anchor="nw")
        inner.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(win,width=e.width))
        motor=ttk.LabelFrame(inner,text="Drive and protection",padding=8);motor.pack(fill="x",pady=4)
        for row,key in enumerate(SETTINGS):
            self.field(motor,row,key,"Ma current index (0–12, each 200 nominal mA)" if key.startswith("Current index") else key)
        gains=ttk.LabelFrame(inner,text="Factory gains and PWM",padding=8);gains.pack(fill="x",pady=4)
        for row,key in enumerate(TUNING):
            self.field(gains,row,key,key+" (Q9 position loop)" if key in ("Kp raw","Ki raw","Kd raw") else key)
        buttons=ttk.Frame(setup);buttons.pack(fill="x",pady=6)
        self.button(buttons,"Apply & save",self.apply,True)
        self.button(buttons,"Reload",self.reload)
        self.button(buttons,"Import profile",self.import_profile,True)
        self.button(buttons,"Export profile",self.export_profile)
        motion=ttk.LabelFrame(self.frames["Response trace"],text="Native motion profile",padding=8);motion.pack(fill="x")
        for row,(label,var,options) in enumerate((("Speed (pulses / native tick)",self.speed,None),("Curve",self.curve,("Constant","Trapezoid","S-curve")),("Ramp (power-of-two ticks)",self.ramp,None))):
            ttk.Label(motion,text=label).grid(row=row,column=0,sticky="w",padx=4,pady=4)
            w=ttk.Combobox(motion,textvariable=var,values=options,state="readonly") if options else ttk.Entry(motion,textvariable=var)
            w.grid(row=row,column=1,sticky="ew",padx=4,pady=4)
        ttk.Label(motion,textvariable=self.profile_info,wraplength=650).grid(row=3,column=0,columnspan=2,sticky="w")
        ttk.Label(self.frames["Response trace"],text="Dashboard plots live position, following error and estimated speed. Export raw samples for analysis.",wraplength=650).pack(anchor="w",pady=8)
        self.button(self.frames["Response trace"],"Dashboard graph",lambda:self.navigate("Dashboard"))
        self.button(self.frames["Response trace"],"Export samples",session.export)
        tune=self.frames["PID tuning"]
        ttk.Label(tune,text="Native PID tuning (Q9)",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(tune,text="Bounded forward/reverse trials of the factory position loop. Temporary gains roll back on Disable. Recommended gains are not saved automatically.",wraplength=650).pack(anchor="w",pady=8)
        self.objective=tk.StringVar(value=PROFILES[1]);ttk.Combobox(tune,textvariable=self.objective,values=PROFILES,state="readonly").pack(anchor="w")
        self.tune=self.button(tune,"Run bounded trials",self.start_tune,True)
        self.button(tune,"Cancel / Disable",session.disable)
        self.use=self.button(tune,"Copy recommended gains to setup",self.use_gains,True)
        ttk.Label(tune,textvariable=self.trial_info,wraplength=650,justify="left").pack(anchor="w",pady=8)
        cal=self.frames["Calibration"]
        ttk.Label(cal,text="Factory encoder calibration",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(cal,textvariable=self.cal_info,wraplength=650).pack(anchor="w",pady=8)
        ttk.Label(cal,text="The successful R02 sweep and board-specific LUT remain unchanged. Initial calibration is performed using the controller menu before UART startup. Do not import another board's LUT.",wraplength=650).pack(anchor="w")
        self.cal_progress=tk.IntVar(value=0)
        ttk.Progressbar(cal,maximum=400,variable=self.cal_progress,length=350).pack(anchor='w',pady=4)
        self.cal_start=self.button(cal,'Start native calibration',session.start_calibration,True)
        self.cal_read=self.button(cal,'Read calibration table',session.read_knots,True)
        self.cal_export=self.button(cal,'Export calibration CSV',self.export_knots)
        self.knots=[]
        self.cal_canvas=tk.Canvas(cal,height=155,background='#151a21',highlightthickness=0);self.cal_canvas.pack(fill='x',pady=6)
        self.cal_canvas.bind('<Configure>',lambda _:self.draw_knots())
        self.button(cal,"Refresh native calibration status",self.reload)
        self.button(cal,"Disable output",session.disable)
        self.button(cal,"Save calibration/status report",lambda:session.report(True))
        phase=self.frames["Phase feedback"]
        ttk.Label(phase,text="Native current feedback and electrical phase",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(phase,textvariable=self.phase_info,wraplength=650,justify="left").pack(anchor="w",pady=8)
        self.button(phase,"Export samples",session.export)
        diag=self.frames["Diagnostics"]
        ttk.Label(diag,text="R02 diagnostic report",style="Heading.TLabel").pack(anchor="w")
        buttons=ttk.Frame(diag);buttons.pack(fill="x")
        self.button(buttons,"Refresh",self.reload);self.button(buttons,"Copy report",session.report);self.button(buttons,"Save report",lambda:session.report(True))
        self.button(buttons,"Acknowledge stall",session.ack)
        body=ttk.Frame(diag);body.pack(fill="both",expand=True,pady=8)
        self.tree=ttk.Treeview(body,columns=("field","value"),show="headings",height=15)
        self.tree.heading("field",text="Native field");self.tree.heading("value",text="Readback");self.tree.column("field",width=300);self.tree.column("value",width=180)
        sb=ttk.Scrollbar(body,orient="vertical",command=self.tree.yview);sb.pack(side="right",fill="y");self.tree.pack(side="left",fill="both",expand=True);self.tree.configure(yscrollcommand=sb.set)
        self.ids={i:self.tree.insert("","end",values=(name,"—")) for i,name in enumerate(FIELDS)}
        ttk.Label(diag,textvariable=self.details,wraplength=650).pack(anchor="w")
        self.console_button=self.button(buttons,"Native serial console",self.open_console)
        self.console_window=None
        # Travel limits deliberately excluded from the R02 scope.
        a.workspace_buttons["Travel limits"].pack_forget()
    def open_console(self):
        if self.console_window is not None and self.console_window.winfo_exists():
            self.console_window.lift();return
        win=tk.Toplevel(self.a.root);self.console_window=win
        win.title("R02 native serial console");win.geometry("720x440")
        box=ttk.Frame(win,padding=8);box.pack(fill="both",expand=True)
        ttk.Label(box,text="Diagnostic reads: 8D + hex selector (e.g. 8D 21). Use normal controls for writes.",wraplength=680).pack(anchor="w")
        row=ttk.Frame(box);row.pack(fill="x",pady=4)
        command=tk.StringVar(value="8D 21");entry=ttk.Entry(row,textvariable=command,width=15);entry.pack(side="left")
        status=tk.StringVar(value="");all_frames=tk.BooleanVar(value=False)
        log=tk.Text(box,background="#151a21",foreground="#e0e5ee",wrap="none",height=16)
        def refresh():
            c=self.s.client
            value=c.traffic_text(all_frames.get()) if c and hasattr(c,"traffic_text") else "No native traffic captured."
            log.configure(state="normal");log.delete("1.0","end");log.insert("end",value);log.configure(state="disabled");log.see("end")
        def copy():
            self.a.root.clipboard_clear();self.a.root.clipboard_append(log.get("1.0","end-1c"))
        def save():
            path=filedialog.asksaveasfilename(parent=win,defaultextension=".txt",filetypes=[("Text","*.txt")])
            if path:
                try:
                    with open(path,"w",encoding="utf-8") as stream:stream.write(log.get("1.0","end-1c")+"\n")
                except OSError as exc:status.set(str(exc))
        # Capture Tk variables on the UI thread, never inside the serial worker.
        def read_command():
            from .r02_native import diagnostic_read
            request=command.get()
            if self.s.action("Diagnostic read",lambda c:diagnostic_read(c,request)):
                status.set("Read requested; refresh log for response.")
        ttk.Button(row,text="Read",command=read_command).pack(side="left",padx=4)
        ttk.Button(row,text="Refresh",command=refresh).pack(side="left")
        ttk.Checkbutton(row,text="Include polling",variable=all_frames,command=refresh).pack(side="left",padx=4)
        ttk.Button(row,text="Copy",command=copy).pack(side="left")
        ttk.Button(row,text="Save",command=save).pack(side="left",padx=4)
        ttk.Label(box,textvariable=status).pack(anchor="w")
        log.pack(fill="both",expand=True);refresh()
    def native_motion_controls(self,selected,extended,move):
        if selected in (4,5) and extended:
            if not self.motion_row.winfo_manager():self.motion_row.pack(fill='x',pady=(0,5),before=self.a.motion_panels[1].master)
            if selected==5:
                self.torque_label.pack(side='left',padx=4);self.torque_entry.pack(side='left')
            else:self.torque_label.pack_forget();self.torque_entry.pack_forget()
            self.lease_entry.configure(state='normal' if move else 'disabled')
            self.torque_entry.configure(state='normal' if move else 'disabled')
        else:self.motion_row.pack_forget()
    def draw_knots(self):
        cv=self.cal_canvas;cv.delete('all')
        if not self.knots:return
        width=max(cv.winfo_width()-24,1);height=max(cv.winfo_height()-24,1)
        cv.create_line(*[v for i,k in enumerate(self.knots) for v in (12+width*i/199,12+height*(1-k/16383))],fill='#66bdf7',width=2)
    def export_knots(self):
        if not self.knots or self.cal_export.cget('state')!='normal':
            self.a.message.set('Read a verified committed calibration table first.');return
        path=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV','*.csv')])
        if path:
            try:
                with open(path,'w',newline='',encoding='utf-8') as f:
                    w=csv.writer(f);w.writerow(('knot_index','native_encoder_raw'));w.writerows(enumerate(self.knots))
            except OSError as exc:self.a.message.set(str(exc))
    def field(self,parent,row,key,label):
        var=tk.StringVar(value="");self.fields[key]=var
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky="w",padx=4,pady=3)
        options=tuple(str(i) for i in range(13)) if key.startswith("Current index") else ()
        w=ttk.Combobox(parent,textvariable=var,values=options,width=16,state="readonly") if options else ttk.Entry(parent,textvariable=var,width=18)
        w.grid(row=row,column=1,sticky="w",padx=5);self.editors.append((w,bool(options)))
    def button(self,parent,label,fn,write=False):
        b=ttk.Button(parent,text=label,command=fn);b.pack(side="left" if parent.winfo_class()=="TFrame" and parent not in self.frames.values() else "top",anchor="w",padx=3,pady=3)
        if write:self.writes.append(b)
        return b
    def navigate(self,name):
        if name=="Dashboard":self.a.workspace_book.select(self.a.workspace_routes[name][1])
        elif name in self.frames:self.a.workspace_book.select(self.frames[name])
        else:self.a.message.set("Travel limits are excluded from native R02.")
    def controls(self,online,disabled,ready):
        for name,b in self.a.workspace_buttons.items():b.configure(state="disabled" if name=="Travel limits" else "normal")
        for b in self.writes:b.configure(state="normal" if disabled and self.baseline is not None else "disabled")
        for w,combo in self.editors:w.configure(state=("readonly" if combo else "normal") if disabled else "disabled")
        if hasattr(self,"tune"):
            self.tune.configure(state="normal" if disabled and ready and self.s.live["data"][0]==2 else "disabled")
            self.use.configure(state="normal" if disabled and self.recommendation is not None else "disabled")
        if hasattr(self,'cal_start'):
            ext=self.s.live.get('extension') if self.s.live else None
            cal_ok=bool(disabled and ext and self.s.live['data'][0]!=0 and not self.s.live['storage'] and not ext['gates'])
            self.cal_start.configure(state='normal' if cal_ok else 'disabled')
            readable=bool(cal_ok and ext['cal_state'] not in (1,2,3,5) and not self.s.live['calibration'] and
                          self.s.live['data'][34]==0 and all(self.s.live['data'][i]==1 for i in (35,36,37)))
            if self.s.live and not readable and (self.s.live['calibration'] or self.s.live['storage'] or
                                               self.s.live['data'][34] or (ext and ext['cal_state']==5)):
                self.knots=[];self.draw_knots()
            self.cal_read.configure(state='normal' if readable else 'disabled')
            self.cal_export.configure(state='normal' if self.knots and readable else 'disabled')
    def render(self,result,kind):
        data=result["data"]
        if len(data)==len(FIELDS):
            # Do not enable a partial settings batch or reuse a stale baseline.
            self.baseline=configuration_values(data) if all(v is not None for v in data.values()) else None
            if self.baseline is not None:
                for key,v in self.baseline.items():self.fields[key].set("" if v is None else str(v))
            else:
                for var in self.fields.values():var.set("")
        for i,v in data.items():self.tree.item(self.ids[i],values=(FIELDS[i],show(i,v)))
        self.cal_info.set("Encoder status {} | LUT ready {} | Knots {} | LUT valid {} | Sweep fault {}".format(data[34],data[35],data[36],data[37],"unknown" if result["calibration"] is None else int(result["calibration"])))
        ext=result.get('extension')
        if ext:
            self.cal_progress.set(ext['cal_progress'])
            self.cal_info.set(self.cal_info.get()+' | Last sweep: '+('idle','queued','sweeping','cancelling','completed','failed/cancelled')[ext['cal_state']])
        if kind=='Read knots':self.knots=result['action_value'];self.draw_knots()
        elif kind=='Calibration' or ext and ext['cal_state'] in (4,5) and self.s.cal_busy:self.knots=[];self.draw_knots()
        self.phase_info.set("Current feedback 1: {} raw\nCurrent feedback 2: {} raw\nElectrical phase: {} / 1024\nNative control demand: {} raw\nCurrent command: {} raw".format(show(42,data[42]),show(43,data[43]),data[44],show(32,data[32]),data[4]))
        self.details.set("PC inhibit: {} | Storage fault: {} | Calibration fault: {}".format(result["inhibit"],result["storage"],result["calibration"]))
        if kind=="PID trial":
            report=result["action_value"];self.recommendation=report["recommended"]["gains"]
            self.trial_info.set("Baseline: {}\nRecommended native gains: {}\nTrials: {}".format(report["baseline"],self.recommendation,report["trials"]))
    def motion_values(self):
        speed=int(self.speed.get());curve=("Constant","Trapezoid","S-curve").index(self.curve.get());shift=int(self.ramp.get())
        if not 1<=speed<=127 or not 0<=shift<=12:raise ValueError("Speed 1–127; ramp 0–12.")
        return speed,(curve,shift)
    def draft(self):return validate_configuration({key:int(var.get()) for key,var in self.fields.items()})
    def reload(self):self.s.action("Read settings",lambda c:None,full=True)
    def apply(self):
        try:draft=self.draft();baseline=dict(self.baseline)
        except (ValueError,TypeError) as exc:self.a.message.set(str(exc));return
        self.s.action("Save settings",lambda c:c.apply_configuration(draft,baseline,self.s.cancel),"Apply and persist native settings? Motor output must be disabled. A flash write occurs for each changed setting.",True)
    def import_profile(self):
        path=filedialog.askopenfilename(filetypes=[("JSON","*.json")])
        if not path:return
        try:
            with open(path,encoding="utf-8") as f:values=parse_profile(f.read())
            for key,v in values.items():self.fields[key].set(str(v))
        except (ValueError,OSError) as exc:self.a.message.set(str(exc))
    def export_profile(self):
        try:value=profile_text(self.draft())
        except (ValueError,TypeError) as exc:self.a.message.set(str(exc));return
        path=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON","*.json")])
        if path:
            try:
                with open(path,"w",encoding="utf-8") as f:f.write(value)
            except OSError as exc:self.a.message.set(str(exc))
    def start_tune(self):
        objective=self.objective.get()
        self.s.action("PID trial",lambda c:run_trials(c,objective,self.s.cancel),"Run bounded 10-degree forward/reverse trials? Confirm unloaded motor, appropriate current, clearance and independent cutoff. Disable cancels.",True)
    def use_gains(self):
        if self.recommendation:
            for key,value in zip(("Kp raw","Ki raw","Kd raw"),self.recommendation):self.fields[key].set(str(value))
            self.navigate("Motor setup")
    def close(self):
        if self.console_window is not None and self.console_window.winfo_exists():self.console_window.destroy()
        self.motion_row.destroy()
        for widget,label in self.old_labels:widget.configure(text=label)
        for frame in self.frames.values():frame.destroy()
        a=self.a
        # Restore the archived UI's navigation, without enabling its protocol.
        a.workspace_buttons["Travel limits"].pack(fill="x",pady=2,before=a.workspace_buttons["Phase feedback"])
