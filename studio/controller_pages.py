"""Native controller pages within the original Studio notebook.

Native factory settings persist immediately. Never translate Q9 gains into the
archived MOTOR Q12 configuration or manufacture unsupported fault data.
"""
import csv
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from studio.core.factory_studio import SETTINGS,TUNING,configuration_values,system_values,validate_system,validate_configuration,profile_text,parse_profile,FIELDS,show
from studio.core.factory_tuning import PROFILES,DEPTHS,run_session_trials,tuning_context
from . import mode_profiles as modes, native_graph, current_vector
from . import preferences, units, controller_native, current_calibration, pid_comparison, calibration_archive
from .setting_help import HELP, LABELS, display_value, valid_value
from .tooltips import attach as tooltip
from .motion_planner import MotionPlanner
from .motion_plan import CURVES
from studio.core.factory_motion import plan_increment,pulses_per_revolution

# Keep the legacy display sleep value in protocol snapshots for compatibility,
# but do not expose it as a Studio motor setting or change it when applying.
SYSTEM_EDITOR_KEYS=tuple(k for k in modes.SYSTEM_KEYS if not k.startswith("Display sleep"))

class NativePages:
    def __init__(self,session):
        self.s=session;self.a=session.app
        self.frames={};self.fields={};self.editors=[];self.writes=[];self.baseline=None;self.system_baseline=None;self.recommendation=None;self.trial_report=None;self.trial_context=None
        self.speed=self.a.rate;self.speed.set("1");self.curve=tk.StringVar(value=self.a.ui_preferences["curve"]);self.ramp=tk.StringVar(value=self.a.ui_preferences["ramp"])
        self.decel=tk.StringVar(value="Same")
        self.profile_info=tk.StringVar(value="Motion uses native pulses per auxiliary tick; RPM depends on microsteps and actual timing.")
        self.cal_info=tk.StringVar(value="Calibration not inspected")
        self.encoder_info=tk.StringVar(value="Waiting for live encoder feedback")
        self.phase_info=tk.StringVar(value="No native phase feedback")
        self.trial_info=tk.StringVar(value="No measured response yet. Run a performance test or automatic tuning.")
        self.details=tk.StringVar(value="Waiting for native data")
        self.diagnostic_result=tk.StringVar(value="No manual read requested.")
        a=self.a
        self.mode_file=a.preferences_path.with_name("native-mode-profiles.json")
        self.mode_error="";self.restore_error="";self.library_error=""
        try:self.mode_profiles=modes.load(self.mode_file)
        except (OSError,ValueError) as exc:self.mode_profiles={};self.restore_error=str(exc)
        self.library_file=a.preferences_path.with_name("named-mode-profiles.json")
        try:self.library=modes.load_library(self.library_file,self.mode_profiles)
        except (ValueError,OSError) as exc:
            self.library={name:{} for name in modes.MODES};self.library_error=str(exc)
        self.mode_error="; ".join(x for x in (self.restore_error,self.library_error) if x)
        self.profile_names={};self.profile_pickers={};self.profile_selected={}
        self.profile_actions={};self.mode_scrolls={}
        self.mode_vars={};self.mode_apply={};self.mode_capture={};self.mode_status={};self.mode_save={}
        self.mode_seeded=set()
        self.mode_checkpoint={};self.mode_redo={};self.mode_switch={}
        self.editor_updating=False
        self.system_redo=None;self.system_undo_target=None
        self.system_conflict=False
        self.system_edit_note=tk.StringVar(value="Read current system settings.")
        self.original_graph_caption=a.graph_caption.get()
        self.quick_children=[(w,w.pack_info()) for w in a.quick_bar.winfo_children() if w.winfo_manager()]
        for w,_ in self.quick_children:w.pack_forget()
        self.system_displays={}
        self.system_rows={};self.mode_rows={};self.editor_tabs={}
        self.parameter_help=tk.StringVar(value="Select a setting to see its purpose and range.")
        style=ttk.Style(a.root)
        style.configure("Edited.TLabel",foreground="#f4b35f")
        style.configure("Invalid.TLabel",foreground="#f28b82")
        style.configure("Edited.TEntry",fieldbackground="#403726")
        style.configure("Edited.TCombobox",fieldbackground="#403726")
        style.map("Edited.TCombobox",fieldbackground=[("readonly","#403726")])
        style.configure("Invalid.TEntry",fieldbackground="#482b30")
        # Native labels in the existing dashboard, restoring the archived UI
        # unchanged when the controller session closes.
        self.old_labels=[]
        for child in a.increment_row.winfo_children():
            if isinstance(child,ttk.Label) and child.cget('text') in ('Hold speed (RPM)','Hold: press and release   Steps: click once'):
                self.old_labels.append((child,child.cget('text')))
                child.configure(text='Speed (pulses/tick)' if child.cget('text')=='Hold speed (RPM)' else '')
        self.increment_unit=tk.StringVar(value="Degrees")
        self.increment_custom=tk.BooleanVar(value=False)
        self.increment_preset=tk.StringVar(value="10")
        self.increment_info=tk.StringVar(value="Waiting for geometry")
        self.jog_distance=tk.StringVar(value="10")
        self.jog_row=ttk.Frame(a.dashboard_motion)
        ttk.Label(self.jog_row,text="Increment").pack(side="left")
        self.jog_picker=ttk.Combobox(self.jog_row,textvariable=self.increment_unit,values=("Degrees","Steps"),state="readonly",width=9)
        self.jog_picker.pack(side="left",padx=3)
        self.jog_picker.bind("<<ComboboxSelected>>",lambda _:self.increment_units_changed())
        self.increment_choices=ttk.Combobox(self.jog_row,textvariable=self.increment_preset,values=("1","5","10","25","45","90","180","360"),state="readonly",width=7)
        self.increment_choices.pack(side="left",padx=3)
        self.custom_check=ttk.Checkbutton(self.jog_row,text="Custom",variable=self.increment_custom,command=self.increment_custom_changed)
        self.custom_check.pack(side="left",padx=3)
        self.jog_distance_label=ttk.Label(self.jog_row,text="Value")
        self.jog_distance_entry=ttk.Entry(self.jog_row,textvariable=self.jog_distance,width=10)
        self.increment_details=ttk.Label(self.jog_row,textvariable=self.increment_info)
        self.increment_details.pack(side="left",padx=4)
        self.planner_button=ttk.Button(session.motion_selector,text="Motion planner",command=self.toggle_planner)
        self.planner_button.pack(side="left",padx=4)
        self.motion_row=ttk.Frame(a.dashboard_motion)
        self.speed_label=ttk.Label(self.motion_row,text='Speed (pulses/tick)')
        self.speed_entry=ttk.Entry(self.motion_row,textvariable=a.rate,width=7)
        self.motion_label=ttk.Label(self.motion_row,text='Duration (native ticks)')
        self.lease_entry=ttk.Entry(self.motion_row,textvariable=a.lease,width=7)
        self.torque_label=ttk.Label(self.motion_row,text='Raw demand (1–1000)')
        self.torque_entry=ttk.Entry(self.motion_row,textvariable=a.torque,width=7)
        self.curve_label=ttk.Label(self.motion_row,text="Finite move profile")
        self.curve_picker=ttk.Combobox(self.motion_row,textvariable=self.curve,values=("Constant","Trapezoid","S-curve"),state="readonly",width=12)
        self.ramp_label=ttk.Label(self.motion_row,text="Accel (2^n ticks)")
        self.ramp_picker=ttk.Combobox(self.motion_row,textvariable=self.ramp,values=tuple(str(i) for i in range(13)),state="readonly",width=4)
        self.decel_label=ttk.Label(self.motion_row,text="Decel")
        self.decel_picker=ttk.Combobox(self.motion_row,textvariable=self.decel,values=("Same",)+tuple(str(i) for i in range(13)),state="readonly",width=5)
        self.curve_picker.bind("<<ComboboxSelected>>",lambda _:self.s.controls())
        for widget,description in (
            (self.jog_picker,"Degrees selects angular travel; Steps selects exact commanded microstep pulses."),
            (self.increment_choices,"Preset distance per direction click. Choose Custom for another value."),
            (self.speed_entry,"Native pulse rate per auxiliary timer tick, not RPM. Physical speed depends on microsteps and timer frequency."),
            (self.curve_picker,"Constant uses fixed pulse rate. Trapezoid and S-curve shape acceleration and deceleration."),
            (self.ramp_picker,"Acceleration ramp duration in native ticks (2 raised to this exponent)."),
            (self.decel_picker,"Deceleration ramp duration; Same links it to acceleration."),
            (self.lease_entry,"Controller-side authorization time in native ticks. Output is inhibited when a torque lease expires."),
            (self.torque_entry,"Bounded raw drive demand. Not calibrated torque in N·m.")):
            tooltip(widget,description)
        a.lease.set('100');a.torque.set('100')
        # Put the native controls in the same sidebar and main notebook,
        # not an overlay replacing the original Studio.
        for name in ("Motor setup","PID tuning","Calibration","Response trace","Diagnostics"):
            frame=ttk.Frame(a.workspace_book,padding=12);a.workspace_book.add(frame,text=name)
            self.frames[name]=frame
        setup=self.frames["Motor setup"]
        heading=ttk.Frame(setup);heading.pack(fill="x")
        ttk.Label(heading,text="Controller settings",style="Heading.TLabel").pack(side="left")
        self.setup_enable=ttk.Button(heading,text="Enable motor",command=session.toggle_motor,state="disabled")
        self.setup_enable.pack(side="right",padx=3)
        self.setup_stop=ttk.Button(heading,text="Stop motion",command=session.stop_motion,style="Stop.TButton",state="disabled")
        self.setup_stop.pack(side="right",padx=3)
        self.setup_enable_note=tk.StringVar(value="")
        ttk.Label(setup,textvariable=self.setup_enable_note,wraplength=620,foreground="#92c6f4").pack(anchor="w")
        toolbar=ttk.Frame(setup);toolbar.pack(fill="x",pady=(6,2))
        self.undo_button=self.button(toolbar,"Undo",self.undo_selected)
        self.redo_button=self.button(toolbar,"Redo",self.redo_selected)
        self.edit_scope=tk.StringVar(value="System settings")
        ttk.Label(toolbar,textvariable=self.edit_scope).pack(side="right",padx=4)
        self.setup_tabs=ttk.Notebook(setup,style="TNotebook",height=100,width=1)
        footer=ttk.Frame(setup);footer.pack(side="bottom",fill="x",pady=(4,0))
        self.defaults_button=ttk.Button(footer,text="Restore defaults",command=self.defaults_selected)
        self.defaults_button.pack(side="left",padx=3)
        self.profile_import=ttk.Button(footer,text="Import profile",command=self.import_selected)
        self.profile_import.pack(side="left",padx=3)
        self.profile_export=ttk.Button(footer,text="Export profile",command=self.export_selected)
        self.profile_export.pack(side="left",padx=3)
        # The tooltip itself carries full descriptions; reserve a fixed help
        # area so hover and status text cannot steal the scroll viewport.
        help_slot=ttk.Frame(setup,height=42);help_slot.pack(side="bottom",fill="x",pady=(4,0));help_slot.pack_propagate(False)
        ttk.Label(help_slot,textvariable=self.parameter_help,wraplength=640,justify="left",anchor="nw").pack(fill="both",expand=True)
        self.setup_tabs.pack(fill="both",expand=True,pady=4)
        self.setup_tabs.bind("<<NotebookTabChanged>>",lambda _:self.update_edit_toolbar())
        # The application hides top-level tabs using Workspace.TNotebook;
        # these ordinary tabs deliberately remain visible.
        system=ttk.Frame(self.setup_tabs,padding=6);self.setup_tabs.add(system,text="System")
        self.editor_tabs[str(system)]="System"
        self.system_status=tk.StringVar(value="Reading controller…")
        buttons=ttk.Frame(system);buttons.pack(side="bottom",fill="x",pady=4)
        scroll=ttk.Frame(system);scroll.pack(fill="both",expand=True)
        canvas=tk.Canvas(scroll,background="#20252d",highlightthickness=0,height=120,width=1);bar=ttk.Scrollbar(scroll,orient="vertical",command=canvas.yview)
        bar.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True);canvas.configure(yscrollcommand=bar.set)
        inner=ttk.Frame(canvas);win=canvas.create_window((0,0),window=inner,anchor="nw")
        self.system_scroll=canvas
        self.system_inner=inner
        def resize_system(event=None,c=canvas,w=win,body=inner):
            # The later mode-editor loop reuses canvas/inner/win names.
            # Bind the System widgets now, rather than resizing UART later.
            if not c.winfo_exists():return
            width=max(1,c.winfo_width())
            c.itemconfigure(w,width=width)
            height=max(body.winfo_reqheight(),body.winfo_height())
            c.configure(scrollregion=(0,0,width,height))
        inner.bind("<Configure>",resize_system)
        canvas.bind("<Configure>",resize_system)
        canvas.bind("<Map>",lambda _,c=canvas:c.after_idle(resize_system))
        canvas.after_idle(resize_system)
        ttk.Label(inner,textvariable=self.system_status,wraplength=620).pack(anchor="w",pady=4)
        ttk.Label(inner,text="Edit System settings while stationary. Apply verifies output shutdown before writing and leaves the motor disabled. Controller values are shown beside each field.",wraplength=620).pack(anchor="w",pady=(0,4))
        modebar=ttk.Frame(inner);modebar.pack(fill="x",pady=4)
        ttk.Label(modebar,text="Operating mode").pack(side="left")
        self.system_mode=ttk.Combobox(modebar,textvariable=a.mode_choice,values=modes.MODES,width=12,state="readonly")
        self.system_mode.pack(side="left",padx=5);self.system_mode.bind("<<ComboboxSelected>>",lambda _:self.s.controls())
        self.system_mode_apply=ttk.Button(modebar,text="Apply mode",command=self.s.apply_mode)
        self.system_mode_apply.pack(side="left")

        groups=(("Motor and motion",("Microsteps","Interpolation","Direction")),
                ("Enable and protection",("EN ","Protection")))
        for title,prefixes in groups:
            group=ttk.LabelFrame(inner,text=title,padding=8);group.pack(fill="x",pady=4)
            for col,label in enumerate(("Parameter","Edit value","Controller")):
                ttk.Label(group,text=label).grid(row=0,column=col,sticky="w",padx=4)
            keys=[key for key in SYSTEM_EDITOR_KEYS if key.startswith(prefixes)]
            for row,key in enumerate(keys,1):self.field(group,row,key,LABELS[key])
        if set(self.fields)!=set(SYSTEM_EDITOR_KEYS):raise ValueError("System settings group coverage incomplete")
        direction=ttk.LabelFrame(inner,text="Shaft direction labels (Studio session)",padding=8);direction.pack(fill="x",pady=4)
        self.native_positive=tk.StringVar(value="Unverified")
        selector=ttk.Combobox(direction,textvariable=self.native_positive,values=("Unverified","CW","CCW"),state="readonly",width=15)
        selector.pack(anchor="w")
        selector.bind("<<ComboboxSelected>>",lambda _:self.s.controls())
        ttk.Label(direction,text="With factory Direction set to CW, observe a positive move from the shaft end. Select its actual CW or CCW rotation here. This only labels the direction buttons; it does not move the motor.",wraplength=590).pack(anchor="w",pady=3)
        recovery=ttk.LabelFrame(inner,text="Stall recovery (Studio session)",padding=8);recovery.pack(fill="x",pady=4)
        self.stall_recovery=tk.StringVar(value="Manual")
        ttk.Combobox(recovery,textvariable=self.stall_recovery,values=("Manual","Clear isolated stall once"),state="readonly",width=25).pack(anchor="w")
        ttk.Label(recovery,text="Optional: acknowledge an isolated stall once after verified output shutdown. Never restarts motion or clears electrical, encoder, calibration or storage faults.",wraplength=590).pack(anchor="w",pady=3)
        transport=ttk.LabelFrame(inner,text="Controller UART transport",padding=8);transport.pack(fill="x",pady=4)
        self.transport_baud=tk.StringVar(value=a.native_baud.get())
        self.transport_address=tk.StringVar(value=a.native_address.get())
        ttk.Label(transport,text="Baud").grid(row=0,column=0,sticky="w")
        self.transport_baud_picker=ttk.Combobox(transport,textvariable=self.transport_baud,values=("9600","19200","25000","38400","57600","115200"),width=10,state="disabled")
        self.transport_baud_picker.grid(row=0,column=1,padx=5)
        self.transport_baud_apply=ttk.Button(transport,text="Change baud",command=lambda:self.change_transport("baud"),state="disabled")
        self.transport_baud_apply.grid(row=0,column=2,padx=4)
        ttk.Label(transport,text="Address").grid(row=1,column=0,sticky="w")
        self.transport_address_picker=ttk.Combobox(transport,textvariable=self.transport_address,values=tuple("{:02X}".format(i) for i in range(0xe0,0xea)),width=10,state="disabled")
        self.transport_address_picker.grid(row=1,column=1,padx=5)
        self.transport_address_apply=ttk.Button(transport,text="Change address",command=lambda:self.change_transport("address"),state="disabled")
        self.transport_address_apply.grid(row=1,column=2,padx=4)
        ttk.Label(transport,text="Change one setting at a time. Output remains inhibited.",wraplength=540).grid(row=2,column=0,columnspan=3,sticky="w",pady=4)
        factory=ttk.LabelFrame(inner,text="Additional read-only controller settings",padding=8)
        detail_toggle=ttk.Button(inner,text="Show additional settings")
        detail_toggle.pack(anchor="w",pady=4)
        def toggle_details():
            if factory.winfo_manager():factory.pack_forget();detail_toggle.configure(text="Show additional settings")
            else:factory.pack(fill="x",pady=4);detail_toggle.configure(text="Hide additional settings")
            self.system_inner.after_idle(resize_system)
        detail_toggle.configure(command=toggle_details)
        self.factory_readback={}
        for row,(i,label,reason) in enumerate(((10,"Alternate microsteps","Factory custom-step memory"),
                (11,"Motor geometry","Set onboard; recalibration required"),
                (14,"Following error limit","Native derived setting"),
                (15,"Saved origin mode","Onboard only; can cause startup motion"),
                (16,"Saved origin speed","Onboard only"),
                (17,"Saved origin direction","Onboard only"),
                (18,"Saved origin position","Onboard only; 65535 = unset"),
                (19,"Saved motion raw","Native startup motion state"),
                (20,"ACC menu index","Current-loop gain is editable as raw value on mode tabs"))):
            ttk.Label(factory,text=label).grid(row=row,column=0,sticky="w",padx=4,pady=2)
            value=ttk.Label(factory,text="—");value.grid(row=row,column=1,sticky="w",padx=6)
            ttk.Label(factory,text=reason,wraplength=290).grid(row=row,column=2,sticky="w",padx=4)
            self.factory_readback[i]=value
        self.system_apply=self.button(buttons,"Apply system settings",self.apply,True)
        self.refresh_settings=self.button(buttons,"Read current settings",self.reload)
        ttk.Label(inner,textvariable=self.system_edit_note,wraplength=620).pack(anchor="w")
        for var in self.fields.values():var.trace_add("write",lambda *_:self.system_edited())
        for index,name in enumerate(modes.MODES):
            frame=ttk.Frame(self.setup_tabs,padding=8);self.setup_tabs.add(frame,text=name)
            self.editor_tabs[str(frame)]=name
            state=tk.StringVar(value="No saved profile");self.mode_status[name]=state
            ttk.Label(frame,textvariable=state,wraplength=620).pack(anchor="w",pady=4)
            ttk.Label(frame,text="Read active values or load factory defaults. Edit and apply to the controller, or save for the next mode switch. Undo and Redo above affect only this tab's editor.",wraplength=620).pack(anchor="w",pady=4)
            ttk.Label(frame,text=("Hardware rating: 3 A. Factory OPEN Ma is 0–2400 in 200-unit steps; native command adds 600 raw units when nonzero." if name=="OPEN" else "Factory closed-loop current regulation is automatic. OPEN Ma is retained in profiles for compatibility; it is not a FOC/UART current limit. Raw demand and ADC feedback are not amperes."),wraplength=620).pack(anchor="w",pady=(0,4))
            chooser=ttk.Frame(frame);chooser.pack(fill="x",pady=(2,4))
            ttk.Label(chooser,text="Profile").pack(side="left")
            initial=next(iter(self.library[name]),"")
            self.profile_selected[name]=initial
            self.profile_names[name]=tk.StringVar(value=initial)
            pick=ttk.Combobox(chooser,textvariable=self.profile_names[name],values=tuple(self.library[name]),state="readonly",width=20)
            pick.pack(side="left",padx=4);self.profile_pickers[name]=pick
            pick.bind("<<ComboboxSelected>>",lambda _,n=name:self.select_named(n))
            new=self.button(chooser,"New",lambda n=name:self.new_named(n))
            rename=self.button(chooser,"Rename",lambda n=name:self.rename_named(n))
            delete=self.button(chooser,"Delete",lambda n=name:self.delete_named(n))
            self.profile_actions[name]=(new,rename,delete)
            scroll=ttk.Frame(frame);scroll.pack(fill="both",expand=True)
            canvas=tk.Canvas(scroll,background="#20252d",highlightthickness=0,height=220)
            bar=ttk.Scrollbar(scroll,orient="vertical",command=canvas.yview)
            bar.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True);canvas.configure(yscrollcommand=bar.set)
            self.mode_scrolls[name]=canvas
            inner=ttk.Frame(canvas);win=canvas.create_window((0,0),window=inner,anchor="nw")
            inner.bind("<Configure>",lambda _,c=canvas:c.configure(scrollregion=c.bbox("all")))
            canvas.bind("<Configure>",lambda e,c=canvas,w=win:c.itemconfigure(w,width=e.width))
            fields=ttk.Frame(inner);fields.pack(anchor="w")
            self.mode_vars[name]={};self.mode_rows[name]={}
            for col,heading in enumerate(("Parameter","Edit value","Controller","Saved profile")):
                ttk.Label(fields,text=heading).grid(row=0,column=col,sticky="w",padx=4)
            for row,key in enumerate(modes.MODE_KEYS,1):
                var=tk.StringVar(value=str(self.library[name].get(initial,{}).get(key,"")))
                self.mode_vars[name][key]=var
                label=ttk.Label(fields,text=LABELS[key]);label.grid(row=row,column=0,sticky="w",padx=4,pady=3)
                # Present the stored OPEN Ma value while retaining its native index
                # in the stored profile and serial protocol.
                if key==modes.MODE_KEYS[0]:
                    shown=tk.StringVar()
                    w=ttk.Combobox(fields,textvariable=shown,values=tuple(str(i*200) for i in range(13)),width=12,state="readonly")
                    def from_index(*_,v=var,d=shown):
                        try:d.set(str(int(v.get())*200) if 0<=int(v.get())<=12 else "")
                        except ValueError:d.set("")
                    def to_index(_,v=var,d=shown):v.set(str(int(d.get())//200))
                    var.trace_add("write",from_index);w.bind("<<ComboboxSelected>>",to_index);from_index()
                else:w=ttk.Entry(fields,textvariable=var,width=14)
                w.grid(row=row,column=1,sticky="w",padx=4,pady=3)
                live_label=ttk.Label(fields,text="—",width=12);live_label.grid(row=row,column=2,sticky="w",padx=5)
                saved_label=ttk.Label(fields,text="—",width=12);saved_label.grid(row=row,column=3,sticky="w",padx=5)
                self.mode_rows[name][key]=(label,w,live_label,saved_label)
                self.bind_help(key,label,w,live_label,saved_label)
            row=ttk.Frame(frame);row.pack(fill="x",pady=6)
            self.mode_capture[name]=self.button(row,"Read active values",lambda n=name:self.capture_mode(n))
            self.mode_save[name]=self.button(row,"Save profile",lambda n=name:self.save_mode(n))
            self.button(row,"Save as",lambda n=name:self.save_as_named(n))
            self.mode_apply[name]=self.button(row,"Apply to controller",lambda n=name:self.apply_mode_profile(n))
            extra=ttk.Frame(frame);extra.pack(fill="x",pady=2)
            self.mode_switch[name]=self.button(extra,"Activate mode",lambda n=name:self.activate_mode(n))
            if name=="UART":self.button(extra,"Motion planner",self.show_planner)
            self.mode_checkpoint[name]=self.editor_values(name)
            for var in self.mode_vars[name].values():var.trace_add("write",lambda *_,n=name:self.mode_edited(n))
            self.update_mode_status(name)
        self.planner=MotionPlanner(a.dashboard_motion,self)
        self.planner.frame.pack_forget()
        self.motion_traces=[]
        for var in (self.speed,self.ramp,self.decel,self.curve,self.jog_distance,self.increment_preset,a.lease,a.torque,a.step_increment):
            token=var.trace_add("write",lambda *_:self.s.controls())
            self.motion_traces.append((var,token))
        self.update_edit_toolbar()
        if self.mode_error:self.a.message.set("Local profile file not loaded: "+self.mode_error)
        trace=self.frames["Response trace"]
        ttk.Label(trace,text="Live graphs",style="Heading.TLabel").pack(anchor="w")
        graphbar=ttk.Frame(trace);graphbar.pack(fill="x",pady=5)
        ttk.Checkbutton(graphbar,text="Freeze all",variable=a.graph_paused,command=session.freeze).pack(side="left",padx=4)
        ttk.Button(graphbar,text="Clear samples",command=session.clear).pack(side="left",padx=3)
        ttk.Button(graphbar,text="Export CSV",command=session.export).pack(side="left",padx=3)
        self.graph_tabs=ttk.Notebook(trace);self.graph_tabs.pack(fill="both",expand=True)
        self.graph_cards={};self.graph_popouts={};self.graph_options={};self.graph_scrolls={};self.graph_axis_widgets={}
        self.graph_tab_names={}
        for view in native_graph.VIEWS:
            page=ttk.Frame(self.graph_tabs,padding=6);self.graph_tabs.add(page,text=view)
            self.graph_tab_names[str(page)]=view
            opt={"range":tk.StringVar(value=a.graph_range.get()),"scale":tk.StringVar(value="Auto"),
                 "span":tk.StringVar(value=""),"lower":tk.StringVar(value=""),"upper":tk.StringVar(value=""),
                 "unit":tk.StringVar(value=a.display_unit.get())}
            if view==current_vector.VIEW:
                prefs=a.ui_preferences
                opt.update(range=tk.StringVar(value=prefs["vector_range"]),
                           vector_scale=tk.StringVar(value=prefs["vector_scale"]),
                           radius=tk.StringVar(value=prefs["vector_radius"]),
                           trail=tk.StringVar(value=prefs["vector_trail"]),
                           rings=tk.BooleanVar(value=prefs["vector_rings"]))
            self.graph_options[view]=opt
            self.build_graph_controls(page,view)
            # Scroll the chart and its supplemental readouts on short displays.
            outer=ttk.Frame(page);outer.pack(fill="both",expand=True)
            scroll=tk.Canvas(outer,background="#20252d",highlightthickness=0,height=150,width=1)
            sb=ttk.Scrollbar(outer,orient="vertical",command=scroll.yview)
            sb.pack(side="right",fill="y");scroll.pack(side="left",fill="both",expand=True)
            scroll.configure(yscrollcommand=sb.set)
            self.graph_scrolls[view]=scroll
            card=ttk.Frame(scroll);window=scroll.create_window((0,0),window=card,anchor="nw")
            def resize(event=None,c=scroll,w=window,body=card):
                c.itemconfigure(w,width=max(1,c.winfo_width()))
                c.configure(scrollregion=(0,0,max(1,c.winfo_width()),body.winfo_reqheight()))
            card.bind("<Configure>",resize);scroll.bind("<Configure>",resize)
            caption=tk.StringVar(value="Waiting for samples");stats=tk.StringVar(value="No samples")
            ttk.Label(card,textvariable=caption,wraplength=620).pack(fill="x",anchor="w")
            cv=tk.Canvas(card,background="#151a21",highlightthickness=0,height=290);cv.pack(fill="x",pady=4)
            self.bind_graph_canvas(cv)
            ttk.Label(card,textvariable=stats,wraplength=620,justify="left").pack(fill="x",anchor="w")
            self.graph_cards[view]=(card,cv,caption,stats)
        self.vector_dashboard=ttk.Frame(a.graph.master)
        self.build_vector_controls(self.vector_dashboard,include_range=False)
        # Phase and ADC details live with their respective trace, not a
        # separate workspace. Keep the existing electrical worksheet.
        self.graph_tabs.bind("<<NotebookTabChanged>>",lambda _:self.graph_tab_changed())
        self.graph_tabs.select(list(native_graph.VIEWS).index(a.graph_view.get()) if a.graph_view.get() in native_graph.VIEWS else 0)
        self.trace_canvas=self.graph_cards["Position"][1]
        self.trace_caption=self.graph_cards["Position"][2]
        self.trace_stats=self.graph_cards["Position"][3]
        ttk.Label(trace,text="Hover over a plot for sample values. Freeze affects display only.",wraplength=650).pack(anchor="w",pady=3)
        tuning_page=self.frames["PID tuning"]
        ttk.Label(tuning_page,text="PID tuning",style="Heading.TLabel").pack(anchor="w")
        tuning_scroll=tk.Canvas(tuning_page,background="#20252d",highlightthickness=0,height=150,width=1)
        tuning_bar=ttk.Scrollbar(tuning_page,orient="vertical",command=tuning_scroll.yview)
        tuning_bar.pack(side="right",fill="y");tuning_scroll.pack(side="left",fill="both",expand=True)
        tuning_scroll.configure(yscrollcommand=tuning_bar.set)
        tune=ttk.Frame(tuning_scroll,padding=4)
        tune_window=tuning_scroll.create_window((0,0),window=tune,anchor="nw")
        def resize_tuning(event=None):
            tuning_scroll.itemconfigure(tune_window,width=max(1,tuning_scroll.winfo_width()))
            tuning_scroll.configure(scrollregion=(0,0,max(1,tuning_scroll.winfo_width()),tune.winfo_reqheight()))
        tune.bind("<Configure>",resize_tuning);tuning_scroll.bind("<Configure>",resize_tuning)
        ttk.Label(tune,text="Adjust the active mode's position-loop gains, or measure the response with controlled UART test moves. Automatic tuning compares temporary gain changes and restores the original values before offering a recommendation.",wraplength=620).pack(anchor="w",pady=4)
        self.tuning_status=tk.StringVar(value="Connect a controller.")
        ttk.Label(tune,textvariable=self.tuning_status,wraplength=680,foreground="#92c6f4").pack(anchor="w",pady=4)
        manual=ttk.LabelFrame(tune,text="Manual gains",padding=8);manual.pack(fill="x",pady=4)
        self.gain_readback=tk.StringVar(value="Kp —  |  Ki —  |  Kd —")
        self.gain_mode=tk.StringVar(value="Select FOC or UART")
        ttk.Label(manual,textvariable=self.gain_mode).pack(anchor="w")
        ttk.Label(manual,textvariable=self.gain_readback).pack(anchor="w",pady=2)
        self.pid_editors={}
        self.pid_widgets={}
        descriptions=(("Kp raw","Kp — response strength","Higher Kp corrects position error more aggressively; too much can oscillate."),
                      ("Ki raw","Ki — steady error correction","Higher Ki removes persistent error; too much can overshoot or wind up."),
                      ("Kd raw","Kd — damping","Higher Kd can reduce overshoot; too much may amplify encoder noise."))
        for name in ("FOC","UART"):
            panel=ttk.Frame(manual);self.pid_editors[name]=panel;self.pid_widgets[name]=[]
            for row,(key,label,description) in enumerate(descriptions):
                ttk.Label(panel,text=label).grid(row=row*2,column=0,sticky="w",pady=(4,0))
                entry=ttk.Entry(panel,textvariable=self.mode_vars[name][key],width=12)
                entry.grid(row=row*2,column=1,sticky="w",padx=6);self.pid_widgets[name].append(entry)
                ttk.Label(panel,text=description,wraplength=560).grid(row=row*2+1,column=0,columnspan=2,sticky="w")
                self.bind_help(key,entry)
        ttk.Label(manual,text="Raw fixed-point gains (Q9), 0–65535. Disable output before applying. These are the same values as the active Motor setup profile.",wraplength=620).pack(anchor="w",pady=4)
        self.manual_gain_button=ttk.Button(manual,text="Apply PID gains",command=self.apply_pid_gains)
        self.manual_gain_button.pack(anchor="w",pady=3)
        self.pid_visible=None
        auto=ttk.LabelFrame(tune,text="Automatic tuning",padding=6);auto.pack(fill="x",pady=4)
        self.objective=tk.StringVar(value=PROFILES[1]);self.depth=tk.StringVar(value="Quick")
        choices=ttk.Frame(auto);choices.pack(fill="x")
        ttk.Label(choices,text="Prioritize").pack(side="left",padx=4)
        objective=ttk.Combobox(choices,textvariable=self.objective,values=PROFILES,state="readonly",width=19)
        objective.pack(side="left",padx=3)
        ttk.Label(choices,text="Test coverage").pack(side="left",padx=4)
        depth=ttk.Combobox(choices,textvariable=self.depth,values=DEPTHS,state="readonly",width=10)
        depth.pack(side="left",padx=3)
        explanations=dict(zip(PROFILES,("Precision: minimize tracking error and overshoot.","Balanced: trade off accuracy, settling speed and control effort.","Speed: prioritize faster settling; overshoot and error still count.","Quiet: reduce corrective drive effort; this is not a noise measurement.")))
        self.objective_help=tk.StringVar()
        def explain(event=None):self.objective_help.set(explanations.get(self.objective.get(),"Choose what the test should prioritize."))
        objective.bind("<<ComboboxSelected>>",explain);explain()
        ttk.Label(auto,textvariable=self.objective_help,wraplength=590).pack(anchor="w",pady=4)
        tooltip(objective,"The selected priority changes the scoring weights; no gains change until you apply a recommendation.")
        tooltip(depth,"Quick tests Kp. Thorough tests Kp, Ki, Kd and combined changes.")
        actions=ttk.Frame(tune);actions.pack(fill="x")
        self.tune=self.button(actions,"Start automatic tuning",self.start_tune,True)
        self.performance=self.button(actions,"Test performance",lambda:self.start_tune(performance=True),True)
        tooltip(self.performance,"Three forward/reverse 10° trials. Measure repeatability, following error, overshoot and settling without changing gains.")
        tooltip(self.tune,"Compare bounded gain adjustments. The original gains are restored before any recommendation is applied.")
        self.button(actions,"Cancel / Disable",session.disable)
        self.use=self.button(actions,"Review recommended gains",self.use_gains,True)
        ttk.Label(tune,text="Quick: proportional gain trials. Thorough: P, I, D and combined trials. Both repeat the baseline and any proposed improvement.",wraplength=680).pack(anchor="w",pady=3)
        ttk.Label(tune,textvariable=self.trial_info,wraplength=650,justify="left").pack(anchor="w",pady=5)
        compare=ttk.Frame(tune);compare.pack(fill="x")
        self.trial_pick=ttk.Combobox(compare,state="disabled",width=29);self.trial_pick.pack(side="left",padx=3)
        self.trial_direction=ttk.Combobox(compare,values=pid_comparison.DIRECTIONS,state="readonly",width=8);self.trial_direction.current(0);self.trial_direction.pack(side="left",padx=3)
        self.trial_view=ttk.Combobox(compare,values=pid_comparison.VIEWS,state="readonly",width=20);self.trial_view.current(0);self.trial_view.pack(side="left",padx=3)
        for picker in (self.trial_pick,self.trial_direction,self.trial_view):picker.bind("<<ComboboxSelected>>",lambda _:self.draw_trials())
        self.trial_canvas=tk.Canvas(tune,height=290,background="#151a21",highlightthickness=0);self.trial_canvas.pack(fill="x",pady=4)
        self.trial_canvas.bind("<Configure>",lambda _:self.draw_trials())
        self.trial_stats=tk.StringVar(value="Measured host response; not control-rate telemetry.")
        ttk.Label(tune,textvariable=self.trial_stats,wraplength=650).pack(anchor="w")
        self.trial_export=self.button(tune,"Export trial samples",self.export_trials);self.trial_export.configure(state="disabled")
        cal_page=self.frames["Calibration"]
        ttk.Label(cal_page,text="Encoder calibration",style="Heading.TLabel").pack(anchor="w")
        cal_scroll=tk.Canvas(cal_page,background="#20252d",highlightthickness=0,height=150,width=1)
        cal_bar=ttk.Scrollbar(cal_page,orient="vertical",command=cal_scroll.yview)
        cal_bar.pack(side="right",fill="y");cal_scroll.pack(side="left",fill="both",expand=True)
        cal_scroll.configure(yscrollcommand=cal_bar.set)
        cal=ttk.Frame(cal_scroll,padding=4)
        cal_window=cal_scroll.create_window((0,0),window=cal,anchor="nw")
        def resize_cal(event=None):
            cal_scroll.itemconfigure(cal_window,width=max(1,cal_scroll.winfo_width()))
            cal_scroll.configure(scrollregion=(0,0,max(1,cal_scroll.winfo_width()),cal.winfo_reqheight()))
        cal.bind("<Configure>",resize_cal);cal_scroll.bind("<Configure>",resize_cal)
        ttk.Label(cal,textvariable=self.cal_info,wraplength=650).pack(anchor="w",pady=8)
        encoder=ttk.LabelFrame(cal,text="Live encoder",padding=6);encoder.pack(fill="x",pady=4)
        ttk.Label(encoder,textvariable=self.encoder_info,wraplength=620,justify="left").pack(anchor="w")
        ttk.Label(encoder,text="Raw sensor and calibrated shaft readings are sampled separately over UART; they are not a synchronized calibration-error measurement.",wraplength=620).pack(anchor="w",pady=3)
        ttk.Label(cal,text="Calibration measures the encoder against the motor. Use this controller and motor together; changing magnet alignment requires recalibration.",wraplength=650).pack(anchor="w")
        self.cal_progress=tk.IntVar(value=0)
        ttk.Progressbar(cal,maximum=400,variable=self.cal_progress,length=350).pack(anchor='w',pady=4)
        calibration_actions=ttk.Frame(cal);calibration_actions.pack(fill='x')
        self.cal_start=self.button(calibration_actions,'Calibrate encoder',session.start_calibration,True)
        self.cal_read=self.button(calibration_actions,'Read calibration',session.read_knots)
        self.cal_read_note=tk.StringVar(value='Connect a controller to inspect calibration.')
        ttk.Label(cal,textvariable=self.cal_read_note,wraplength=620).pack(anchor='w')
        filebar=ttk.Frame(cal);filebar.pack(fill="x")
        self.cal_export=self.button(filebar,"Export CSV",self.export_knots)
        self.cal_save=self.button(filebar,"Save calibration file",self.save_calibration_archive)
        self.cal_open=self.button(filebar,"Inspect saved file",self.inspect_calibration_archive)
        restorebar=ttk.Frame(cal);restorebar.pack(fill="x")
        self.cal_restore=self.button(restorebar,"Restore selected file",self.restore_calibration_archive)
        self.cal_restore.configure(state="disabled");self.saved_calibration=None
        self.archive_note=tk.StringVar(value="Save or inspect an assembly-specific calibration archive. Disable output before restoring with matching firmware.")
        ttk.Label(cal,textvariable=self.archive_note,wraplength=620).pack(anchor="w",pady=3)
        self.knots=[];self.cal_geometry=None
        self.cal_canvas=tk.Canvas(cal,height=155,background='#151a21',highlightthickness=0);self.cal_canvas.pack(fill='x',pady=6)
        self.cal_canvas.bind('<Configure>',lambda _:self.draw_knots())
        cal_tools=ttk.Frame(cal);cal_tools.pack(fill="x")
        self.button(cal_tools,"Refresh status",lambda:self.s.action("Read settings",lambda c:None,full=True))
        self.button(cal_tools,"Disable",session.disable)
        self.button(cal_tools,"Save status report",lambda:session.report(True))
        phase=self.graph_cards["Electrical phase"][0]
        ttk.Label(phase,textvariable=self.phase_info,wraplength=620,justify="left").pack(anchor="w",pady=6)
        current=self.graph_cards["Current feedback"][0]
        self.current_reference=tk.StringVar(value="No electrical reference captured.")
        self.current_read=self.button(current,"Read electrical reference",self.read_electrical_reference)
        ttk.Label(current,textvariable=self.current_reference,wraplength=620,justify="left").pack(anchor="w",pady=6)
        ttk.Label(current,text="ADC counts are not calibrated amperes. Reference readings are sequential, not simultaneous.",wraplength=620).pack(anchor="w")
        self.button(current,"Current calibration worksheet",self.open_current_calibration)
        self.current_cal_window=None
        diag=self.frames["Diagnostics"]
        ttk.Label(diag,text="Controller diagnostics",style="Heading.TLabel").pack(anchor="w")
        buttons=ttk.Frame(diag);buttons.pack(fill="x")
        self.button(buttons,"Refresh",self.reload);self.button(buttons,"Copy report",session.report);self.button(buttons,"Save report",lambda:session.report(True))
        self.button(buttons,"Acknowledge stall",session.ack)
        self.copy_error_button=self.button(buttons,"Copy connection error",a.copy_connection_error)
        body=ttk.Frame(diag);body.pack(fill="both",expand=True,pady=8)
        self.tree=ttk.Treeview(body,columns=("field","value"),show="headings",height=15)
        self.tree.heading("field",text="Native field");self.tree.heading("value",text="Readback");self.tree.column("field",width=300);self.tree.column("value",width=180)
        sb=ttk.Scrollbar(body,orient="vertical",command=self.tree.yview);sb.pack(side="right",fill="y");self.tree.pack(side="left",fill="both",expand=True);self.tree.configure(yscrollcommand=sb.set)
        self.ids={i:self.tree.insert("","end",values=(name,"—")) for i,name in enumerate(FIELDS)}
        ttk.Label(diag,textvariable=self.details,wraplength=650).pack(anchor="w")
        self.console_button=self.button(buttons,"Native serial console",self.open_console)
        self.console_window=None
        # Travel limits deliberately excluded from the current firmware scope.
        a.workspace_buttons["Travel limits"].pack_forget()
        a.workspace_buttons["Phase feedback"].pack_forget()
    def open_current_calibration(self):
        if self.current_cal_window is not None and self.current_cal_window.winfo_exists():
            self.current_cal_window.lift();return
        win=tk.Toplevel(self.a.root);self.current_cal_window=win
        win.title("Current calibration worksheet");win.geometry("620x500")
        box=ttk.Frame(win,padding=12);box.pack(fill="both",expand=True)
        ttk.Label(box,text="Offline bench calibration",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(box,text="Enter independently time-aligned signed measurements: offset minus ADC count, measured winding current in mA. At least five distinct points, both polarities and near zero. Do not use supply current or commanded Ma. This worksheet does not start motion or set a current limit.",wraplength=570).pack(anchor="w",pady=8)
        channel=tk.StringVar(value="1")
        ttk.Combobox(box,textvariable=channel,values=("1","2"),state="readonly",width=5).pack(anchor="w")
        ttk.Label(box,text="One pair per line: signed counts, signed mA").pack(anchor="w",pady=4)
        entry=tk.Text(box,height=8,background="#151a21",foreground="#d7e1eb",insertbackground="#d7e1eb")
        entry.pack(fill="both",expand=True)
        status=tk.StringVar(value="No measurements entered.")
        ttk.Label(box,textvariable=status,wraplength=570,justify="left").pack(anchor="w",pady=8)
        def calculate():
            try:
                points=current_calibration.parse_points(entry.get("1.0","end"))
                result=current_calibration.fit(int(channel.get()),points)
            except ValueError as exc:status.set(str(exc));return None
            status.set("ADC {}: {:.6g} mA/count; intercept {:.3g} mA.\\nRMS residual {:.3g} mA; maximum {:.3g} mA.\\nMeasured interval {} to {} counts ({} pairs). Diagnostic fit only, not a verified current limit.".format(result.channel,result.milliamps_per_count,result.offset_milliamps,result.rms_error_milliamps,result.max_error_milliamps,result.lower,result.upper,result.samples))
            return points,result
        def save():
            value=calculate()
            if value is None:return
            points,result=value
            path=filedialog.asksaveasfilename(parent=win,defaultextension=".csv",filetypes=[("Calibration evidence","*.csv")])
            if not path:return
            try:
                with open(path,"w",newline="",encoding="utf-8") as stream:
                    current_calibration.export(stream,result.channel,points,result)
            except OSError as exc:status.set(str(exc))
        row=ttk.Frame(box);row.pack(fill="x")
        ttk.Button(row,text="Calculate fit",command=calculate).pack(side="left")
        ttk.Button(row,text="Export evidence",command=save).pack(side="left",padx=6)
        ttk.Button(row,text="Close",command=win.destroy).pack(side="right")
    def open_console(self):
        if self.console_window is not None and self.console_window.winfo_exists():
            self.console_window.lift();return
        win=tk.Toplevel(self.a.root);self.console_window=win
        win.title("Native serial console");win.geometry("720x440")
        box=ttk.Frame(win,padding=8);box.pack(fill="both",expand=True)
        ttk.Label(box,text="Diagnostic reads: 8D + hex selector (e.g. 8D 21). Use normal controls for writes.",wraplength=680).pack(anchor="w")
        row=ttk.Frame(box);row.pack(fill="x",pady=4)
        command=tk.StringVar(value="8D 21");entry=ttk.Entry(row,textvariable=command,width=15);entry.pack(side="left")
        status=self.diagnostic_result;all_frames=tk.BooleanVar(value=False)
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
            request=command.get()
            if self.s.diagnostic_read(request):
                status.set("Read requested…")
        ttk.Button(row,text="Read",command=read_command).pack(side="left",padx=4)
        ttk.Button(row,text="Refresh",command=refresh).pack(side="left")
        ttk.Checkbutton(row,text="Include polling",variable=all_frames,command=refresh).pack(side="left",padx=4)
        ttk.Button(row,text="Copy",command=copy).pack(side="left")
        ttk.Button(row,text="Save",command=save).pack(side="left",padx=4)
        ttk.Label(box,textvariable=status).pack(anchor="w")
        log.pack(fill="both",expand=True);refresh()
    def native_motion_controls(self,selected,extended,move):
        # Repack only when the movement type changes, not on every poll.
        finite=selected in (2,6)
        idle=bool(self.s.available() and not self.s.hold_active and not (self.s.live and self.s.live["data"].get(25)))
        self.jog_picker.configure(state="readonly" if idle else "disabled")
        self.increment_choices.configure(state="readonly" if idle and not self.increment_custom.get() else "disabled")
        self.custom_check.configure(state="normal" if idle else "disabled")
        self.jog_distance_entry.configure(state="normal" if idle else "disabled")
        independent=self.independent_ramps()
        layout=(selected,extended,independent)
        shaped=extended and self.curve.get()!="Constant"
        self.decel_picker.configure(values=("Same",)+tuple(str(i) for i in range(13)) if independent else ("Same",),state="readonly" if finite and shaped and idle else "disabled")
        if selected==2:
            if not self.jog_row.winfo_manager():self.jog_row.pack(fill="x",pady=(0,3),before=self.a.motion_panels[1].master)
            self.increment_custom_changed(refresh=False)
            try:
                angle,count,ppr=self.increment_values()
                self.increment_info.set("{} pulses | {:.4g}° | {}/rev".format(count,float(angle),ppr))
            except (ValueError,TypeError,ArithmeticError,KeyError) as exc:self.increment_info.set(str(exc))
        else:self.jog_row.pack_forget()
        if getattr(self,"motion_layout",None)==layout:
            if finite:self.ramp_picker.configure(state="readonly" if shaped and idle else "disabled")
            return
        self.motion_layout=layout
        for widget in (self.speed_label,self.speed_entry,self.motion_label,self.lease_entry,self.torque_label,self.torque_entry,
                       self.curve_label,self.curve_picker,self.ramp_label,self.ramp_picker,self.decel_label,self.decel_picker):widget.pack_forget()
        if finite:
            if not self.motion_row.winfo_manager():self.motion_row.pack(fill="x",pady=(0,5),before=self.a.motion_panels[1].master)
            self.speed_label.pack(side="left");self.speed_entry.pack(side="left",padx=4)
            self.curve_label.pack(side="left");self.curve_picker.pack(side="left",padx=4)
            self.ramp_label.configure(text="Accel (2^n ticks)" if independent else "Ramp (2^n ticks)")
            self.ramp_label.pack(side="left",padx=(8,2));self.ramp_picker.pack(side="left",padx=4)
            self.decel_label.pack(side="left",padx=(5,2));self.decel_picker.pack(side="left",padx=2)
            self.curve_picker.configure(state="readonly" if extended else "disabled")
            self.ramp_picker.configure(state="readonly" if extended and self.curve.get()!="Constant" else "disabled")
        elif selected in (3,4,5) and extended:
            if not self.motion_row.winfo_manager():self.motion_row.pack(fill="x",pady=(0,5),before=self.a.motion_panels[1].master)
            if selected==5:
                self.torque_label.pack(side="left");self.torque_entry.pack(side="left",padx=4)
            else:
                self.speed_label.pack(side="left");self.speed_entry.pack(side="left",padx=4)
            if selected==5:
                self.motion_label.pack(side="left",padx=4);self.lease_entry.pack(side="left",padx=4)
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
    def save_calibration_archive(self):
        if not self.knots or self.cal_geometry is None:return
        label=simpledialog.askstring("Calibration assembly","Enter a unique label for this exact controller, motor and encoder assembly.",parent=self.a.root)
        if label is None:return
        try:content=calibration_archive.encode(self.knots,self.cal_geometry,label)
        except ValueError as exc:self.archive_note.set(str(exc));return
        path=filedialog.asksaveasfilename(parent=self.a.root,defaultextension=".json",filetypes=[("Calibration archive","*.json")])
        if not path:return
        try:
            with open(path,"w",encoding="utf-8") as stream:stream.write(content)
            self.archive_note.set("Saved 200 calibration records for "+label+". Keep this file with the same assembly.")
        except OSError as exc:self.archive_note.set(str(exc))
    def inspect_calibration_archive(self):
        path=filedialog.askopenfilename(parent=self.a.root,filetypes=[("Calibration archive","*.json")])
        if not path:return
        try:
            with open(path,encoding="utf-8") as stream:doc=calibration_archive.decode(stream.read(32769))
            geometry=self.s.full.get(11)
            match="Geometry matches current controller." if geometry==doc["geometry"] else "Geometry does not match or is unknown."
            self.saved_calibration=doc
            self.archive_note.set("Valid saved file: {} | geometry {} | 200 records. {} No writes sent.".format(doc["assembly"],doc["geometry"],match))
        except (OSError,ValueError) as exc:
            self.saved_calibration=None;self.archive_note.set("File rejected: "+str(exc))
        self.s.controls()
    def restore_calibration_archive(self):
        doc=self.saved_calibration
        if doc is None or str(self.cal_restore.cget("state"))=="disabled":return
        label=simpledialog.askstring("Confirm exact assembly","Type the saved assembly label exactly: "+doc["assembly"]+"\nOnly restore if the controller, motor and magnet alignment have not changed.",parent=self.a.root)
        if label!=doc["assembly"]:
            self.archive_note.set("Assembly confirmation did not match. No writes sent.");return
        if self.s.restore_calibration(doc):
            self.archive_note.set("Restoring archive; output stays inhibited.")
    def field(self,parent,row,key,label):
        var=tk.StringVar(value="");self.fields[key]=var
        caption=ttk.Label(parent,text=label);caption.grid(row=row,column=0,sticky="w",padx=4,pady=3)
        choices={}
        if key.startswith("EN "):choices={"Active low":0,"Active high":1,"Hold (ignore EN pin)":2}
        elif key.startswith("Direction"):choices={"CW":0,"CCW":1}
        elif key.startswith("Protection"):choices={"Off":0,"On":1}
        elif key.startswith("Interpolation"):choices={"Off":0,"On":1}
        if choices:
            shown=tk.StringVar(value="");self.system_displays[key]=(shown,choices)
            w=ttk.Combobox(parent,textvariable=shown,values=tuple(choices),width=22,state="readonly")
            def edit(*_):
                if shown.get() in choices:var.set(str(choices[shown.get()]))
            shown.trace_add("write",edit)
        else:
            w=ttk.Entry(parent,textvariable=var,width=18)
            if key.startswith("Microsteps"):
                # Allow a temporary empty draft so the value can be replaced.
                # Reject out-of-range keystrokes and pastes instead of silently
                # clamping them to a different motor setting. Apply also
                # validates the final integer independently.
                def valid_microsteps(proposed):
                    return proposed=="" or (len(proposed)<=3 and proposed.isascii() and
                        proposed.isdecimal() and 1<=int(proposed)<=256)
                w.configure(validate="key",validatecommand=(w.register(valid_microsteps),"%P"))
        w.grid(row=row,column=1,sticky="w",padx=5);self.editors.append((w,bool(choices)))
        readout=ttk.Label(parent,text="—");readout.grid(row=row,column=2,sticky="w",padx=5)
        self.system_rows[key]=(caption,w,readout)
        self.bind_help(key,caption,w,readout)
    def bind_help(self,key,*widgets):
        for widget in widgets:
            widget.bind("<Enter>",lambda _,k=key:self.parameter_help.set(HELP[k]),add="+")
            widget.bind("<FocusIn>",lambda _,k=key:self.parameter_help.set(HELP[k]),add="+")
            tooltip(widget,HELP[key])
    def mark_field(self,key,raw,reference,label,widget):
        valid=valid_value(key,raw)
        edited=reference is not None and raw!=str(reference)
        label.configure(style="Invalid.TLabel" if raw and not valid else "Edited.TLabel" if edited else "TLabel")
        if isinstance(widget,ttk.Combobox):
            widget.configure(style="Edited.TCombobox" if edited else "TCombobox")
        else:widget.configure(style="Invalid.TEntry" if raw and not valid else "Edited.TEntry" if edited else "TEntry")
    def mark_tab(self,name,dirty):
        for tab,scope in self.editor_tabs.items():
            if scope==name:
                caption=name+(" *" if dirty else "")
                if self.setup_tabs.tab(tab,"text")!=caption:self.setup_tabs.tab(tab,text=caption)
                break
    def button(self,parent,label,fn,write=False):
        b=ttk.Button(parent,text=label,command=fn);b.pack(side="left" if parent.winfo_class()=="TFrame" and parent not in self.frames.values() else "top",anchor="w",padx=3,pady=3)
        if write:self.writes.append(b)
        return b
    def toggle_planner(self):
        if self.planner.frame.winfo_manager():self.hide_planner()
        else:self.show_planner()
    def hide_planner(self):
        self.planner.frame.pack_forget()
        self.planner_button.configure(text="Motion planner")
    def show_planner(self):
        self.navigate("Dashboard")
        if not self.planner.frame.winfo_manager():self.planner.frame.pack(fill="x",pady=(8,4))
        self.planner_button.configure(text="Hide planner")
        self.planner.refresh()
    def navigate(self,name):
        if self.s.hold_active:self.s.hold_release(abort=True)
        if name=="Dashboard":self.a.workspace_book.select(self.a.workspace_routes[name][1])
        elif name in self.frames:self.a.workspace_book.select(self.frames[name])
        else:self.a.message.set("Travel limits are excluded from native controller.")
    def change_transport(self,which):
        live=self.s.live
        if not live or not live.get("verified") or not (live.get("extension") or {}).get("transport_config") or not live["inhibit"]:return
        if which=="baud":self.s.change_transport(int(self.transport_baud.get()),int(self.a.native_address.get(),16))
        elif which=="address":self.s.change_transport(int(self.a.native_baud.get()),int(self.transport_address.get(),16))
    def pending_controller_edits(self):
        if not self.s.live or self.system_baseline is None or self.baseline is None:return "Read controller settings first."
        if self.system_conflict or self.system_dirty():return "Apply or discard pending System settings before enabling."
        name=modes.MODES[self.s.live["data"][0]]
        try:
            if self.mode_draft(name)!=modes.capture(self.baseline):return "Apply or read active "+name+" settings before enabling."
        except (ValueError,TypeError,KeyError):return "Review the active "+name+" settings before enabling."
        return ""
    def system_can_apply(self):
        live=self.s.live
        if not (live and live.get("verified") and not self.s.cal_busy and self.s.available()
                and self.s.velocity is None and not self.s.hold_active and not live.get("storage")
                and not live["data"].get(25) and self.system_baseline is not None
                and not self.system_conflict):
            return False
        try:self.draft()
        except (ValueError,TypeError,KeyError):return False
        return self.system_dirty()
    def controls(self,online,disabled,ready):
        self.setup_enable.configure(text=self.a.dashboard_enable.cget("text"),state=self.a.dashboard_enable.cget("state"),style=self.a.dashboard_enable.cget("style"))
        self.setup_stop.configure(state=self.a.dashboard_stop.cget("state"))
        self.setup_enable_note.set(self.pending_controller_edits() if disabled else "")
        for name,b in self.a.workspace_buttons.items():b.configure(state="disabled" if name in ("Travel limits","Phase feedback") else "normal")
        for b in self.writes:b.configure(state="normal" if disabled and self.system_baseline is not None else "disabled")
        # Drafting is local; the apply transaction, not the widgets, owns
        # the hardware shutdown boundary. Never write while moving.
        editable=bool(online and self.s.live.get("verified") and not self.s.cal_busy and self.system_baseline is not None and not self.s.live["data"].get(25) and self.s.velocity is None and not self.s.hold_active)
        for w,combo in self.editors:w.configure(state=("readonly" if combo else "normal") if editable else "disabled")
        self.refresh_settings.configure(state="normal" if online and self.s.velocity is None else "disabled")
        self.system_apply.configure(state="normal" if self.system_can_apply() else "disabled")
        self.update_system_note()
        self.system_mode.configure(state=self.a.mode_picker.cget("state"))
        self.system_mode_apply.configure(state=self.a.apply_mode_button.cget("state"))
        ext=(self.s.live.get("extension") or {}) if self.s.live else {}
        transport_ok=bool(disabled and ext.get("transport_config") and self.s.live["owner"]==1 and not self.s.live["storage"])
        for picker,button in ((self.transport_baud_picker,self.transport_baud_apply),(self.transport_address_picker,self.transport_address_apply)):
            picker.configure(state="readonly" if transport_ok else "disabled");button.configure(state="normal" if transport_ok else "disabled")
        for name in modes.MODES:
            active=bool(self.s.live and self.s.live["data"][0]==modes.MODES.index(name))
            self.mode_switch[name].configure(state="normal" if online and self.s.live.get("verified") and not active else "disabled")
            self.mode_capture[name].configure(state="normal" if online and active and self.s.velocity is None else "disabled")
            self.update_mode_status(name)
        if hasattr(self,"current_read"):
            idle=bool(online and self.s.live and self.s.live.get("verified") and self.s.live["data"][25]==0 and self.s.velocity is None and self.s.available())
            self.current_read.configure(state="normal" if idle else "disabled")
        if hasattr(self,"tune"):
            reason=self.tuning_blocker(disabled)
            self.tuning_status.set(reason or ("Ready. Output inhibited." if disabled else "Ready. Prior UART hold will be restored only after successful verification."))
            self.tune.configure(state="normal" if not reason else "disabled")
            self.performance.configure(state="normal" if not reason else "disabled")
            self.use.configure(state="normal" if disabled and ready and self.recommendation_valid() else "disabled")
            d=self.s.full
            self.gain_readback.set(" | ".join("{} {}".format(key,d.get(i) if d.get(i) is not None else "—") for key,i in (("Kp",21),("Ki",22),("Kd",23))))
            name=modes.MODES[self.s.live["data"][0]] if self.s.live else None
            if name not in self.pid_editors:name=None
            if name!=self.pid_visible:
                for panel in self.pid_editors.values():panel.pack_forget()
                if name:self.pid_editors[name].pack(fill="x",before=self.manual_gain_button)
                self.pid_visible=name
            self.gain_mode.set("Active mode: "+name if name else "Select FOC or UART to edit position-loop gains")
            for mode,entries in self.pid_widgets.items():
                for entry in entries:entry.configure(state="normal" if disabled and mode==name and self.baseline is not None else "disabled")
            self.manual_gain_button.configure(state="normal" if disabled and name and self.baseline is not None else "disabled")
        if hasattr(self,'cal_start'):
            ext=self.s.live.get('extension') if self.s.live else None
            cal_ok=bool(disabled and ext and self.s.live['data'][0]!=0 and not self.s.live['storage'] and not ext['gates'])
            self.cal_start.configure(state='normal' if cal_ok else 'disabled')
            live=self.s.live;d=live["data"] if live else {}
            readable=bool(online and live.get("verified") and ext and d.get(0) in (1,2) and not d.get(25) and
                          (not ext["gates"] or d.get(0)==2 and self.s.velocity is None) and
                          ext["cal_state"] not in (*controller_native.CAL_BUSY_STATES,5) and not live["calibration"] and not live["storage"] and
                          d.get(34)==0 and all(d.get(i)==1 for i in (35,36,37)))
            reason="Ready to read; no movement or writes." if readable else "Stop motion; select FOC or UART with a valid encoder calibration. Disable output for a FOC read."
            if self.s.cal_busy:reason="Calibration running; wait for completion."
            elif not live:reason="Waiting for controller readback."
            elif live.get("calibration") or d.get(34) or any(d.get(i)!=1 for i in (35,36,37)):reason="Calibration or encoder validity not confirmed."
            elif live.get("storage"):reason="Storage fault prevents reading."
            self.cal_read_note.set(reason)
            if self.s.live and not readable and (self.s.live['calibration'] or self.s.live['storage'] or
                                               self.s.live['data'][34] or (ext and ext['cal_state']==5)):
                self.knots=[];self.draw_knots()
            self.cal_read.configure(state='normal' if readable else 'disabled')
            self.cal_export.configure(state='normal' if self.knots and readable else 'disabled')
            self.cal_save.configure(state='normal' if self.knots and readable and self.cal_geometry in (25,50) else 'disabled')
            restore_ok=bool(cal_ok and ext.get("calibration_restore") and live["owner"]==1 and self.saved_calibration and self.saved_calibration["geometry"]==d.get(11) and self.s.available())
            self.cal_restore.configure(state="normal" if restore_ok else "disabled")
    def render(self,result,kind):
        data=result["data"]
        if len(data)==len(FIELDS):
            # Do not enable a partial settings batch or reuse a stale baseline.
            mode_required={SETTINGS[modes.MODE_KEYS[0]][3]}|{v[1] for v in TUNING.values()}
            self.baseline=configuration_values(data) if all(data.get(i) is not None for i in mode_required) else None
            values=system_values(data)
            fresh=values if all(v is not None for v in values.values()) else None
            if (self.system_conflict or self.system_dirty() or self.system_redo is not None or self.system_undo_target is not None) and kind not in ("Read settings","Save system settings"):
                if fresh!=self.system_baseline:self.system_conflict=True
                # Preserve editor text on link recovery. Display current
                # controller readback separately, but require explicit review.
                if self.system_conflict:self.system_baseline=fresh
                self.update_system_note()
            else:
                if fresh!=self.system_baseline or kind in ("Read settings","Save system settings","open"):
                    self.system_redo=None;self.system_undo_target=None
                self.system_baseline=fresh;self.system_conflict=False;self.restore_system(fresh)
        name=modes.MODES[data[0]]
        if name not in self.mode_seeded and self.baseline is not None and len(data)==len(FIELDS):
            try:initial=modes.capture(self.baseline)
            except (ValueError,TypeError):pass
            else:
                # A default is available in each library, but never replace
                # the active controller's settings with defaults on connect.
                if self.editor_values(name)==self.mode_checkpoint.get(name,{}):
                    self.seed_live_profile(name,initial)
                self.mode_seeded.add(name)
        if kind in ("open","UART transport"):
            self.transport_baud.set(self.a.native_baud.get());self.transport_address.set(self.a.native_address.get())
        self.system_status.set("Active mode: {} | Motor geometry: {} | UART: {} / {}".format(modes.MODES[data[0]],data[11],show(1,self.s.full.get(1)),show(2,self.s.full.get(2))))
        if kind.startswith("Capture "):
            name=kind[len("Capture "):]
            if name in modes.MODES and data[0]==modes.MODES.index(name) and self.baseline is not None:
                try:
                    values=modes.capture(self.baseline)
                    self.set_editor(name,values,checkpoint=True)
                    self.a.message.set("Captured fresh "+name+" values; Save profile to retain them.")
                except (ValueError,TypeError) as exc:self.a.message.set(str(exc))
            else:self.a.message.set("Mode changed or settings unavailable; profile not captured.")
        if kind=="Mode" and isinstance(result.get("action_value"),dict):
            self.mode_profiles=result["action_value"]
            active=modes.MODES[data[0]]
            if self.baseline is not None and not self.mode_has_unsaved(active):
                try:self.seed_live_profile(active,modes.capture(self.baseline))
                except (ValueError,TypeError):pass
        if kind.startswith("Apply ") and kind.endswith(" profile") and isinstance(result.get("action_value"),dict):
            name=kind[6:-8]
            if name in modes.MODES:
                values=result["action_value"]
                local=dict(self.mode_profiles);local[name]=values
                try:
                    if self.restore_error:raise ValueError("Restore file unreadable; repair or move it before reconnecting")
                    modes.save(self.mode_file,local,expected=self.mode_profiles);self.mode_profiles=local
                except (OSError,ValueError) as exc:
                    self.restore_error=str(exc)
                    self.a.message.set("Controller applied; PC restore profile not saved: "+str(exc))
                self.set_editor(name,values,checkpoint=True)
        for name in modes.MODES:self.update_mode_status(name)
        cached=set(result.get("cached_fields",()))
        for i,v in data.items():
            values=(FIELDS[i],show(i,v)+(" (cached)" if i in cached else ""))
            if tuple(self.tree.item(self.ids[i],"values"))!=values:self.tree.item(self.ids[i],values=values)
        for i,label in self.factory_readback.items():
            value=show(i,self.s.full.get(i))+(" (cached)" if i in cached else "")
            if label.cget("text")!=value:label.configure(text=value)
        sensor=result.get("raw_encoder");sample=result.get("sample")
        calibrated=sample[1]&65535 if sample is not None and self.s.position is not None else None
        self.encoder_info.set("Raw sensor: {}\nCalibrated single-turn angle: {}\nMulti-turn encoder: {}".format("Unavailable" if sensor is None else "{} / 16384 ({:.3f}°)".format(sensor,sensor*360/16384),"Unavailable" if calibrated is None else "{} / 65536 ({:.3f}°)".format(calibrated,calibrated*360/65536),"Unavailable" if self.s.position is None else "{:.6f} rev".format(self.s.position/65536)))
        self.cal_info.set("Encoder status {} | LUT ready {} | Knots {} | LUT valid {} | Sweep fault {}".format(data[34],data[35],data[36],data[37],"unknown" if result["calibration"] is None else int(result["calibration"])))
        ext=result.get('extension')
        if ext:
            self.cal_progress.set(ext['cal_progress'])
            self.cal_info.set(self.cal_info.get()+' | Last sweep: '+('idle','queued','sweeping','cancelling','completed','failed/cancelled')[ext['cal_state']])
        if kind in ('Read knots','Restore calibration'):
            if result.get("calibration_read_error"):
                self.knots=[];self.cal_geometry=None;self.archive_note.set(result["calibration_read_error"])
            else:
                self.knots=result['action_value'];self.cal_geometry=data[11]
                self.archive_note.set("Restored and verified all 200 committed records; output remains inhibited." if kind=="Restore calibration" else "Read all 200 records. Save calibration file to preserve this assembly's data.")
            self.draw_knots()
        elif kind=='Calibration' or ext and ext['cal_state'] in (4,5) and self.s.cal_busy:self.knots=[];self.cal_geometry=None;self.draw_knots()
        self.planner.refresh_if_changed()
        self.phase_info.set("Current feedback 1: {} raw\nCurrent feedback 2: {} raw\nElectrical phase: {} / 1024\nNative closed-loop demand: {} raw\nStored OPEN Ma: {} (not measured current)".format(show(42,data[42]),show(43,data[43]),data[44],show(32,data[32]),data[4]))
        self.details.set("PC inhibit: {} | Storage fault: {} | Calibration fault: {}".format(result["inhibit"],result["storage"],result["calibration"]))
        if kind=="Electrical reference":
            self.current_reference.set(controller_native.current_reference_text(result["action_value"]))
        if kind in ("PID trial","Performance test"):
            report=result["action_value"];self.trial_report=report
            state="Previous hold restored." if report.get("restored_hold") else "Output inhibited."
            if kind=="Performance test":
                self.recommendation=None;self.trial_context=None
                def endpoint_spread(direction):
                    endpoints=[t[direction]["trace"][-1][3] for t in report["trials"]]
                    return (max(endpoints)-min(endpoints))*360/65536
                self.trial_info.set("Performance: 3 forward/reverse pairs; no gain changes. {}\nEndpoint repeatability (encoder peak-to-peak): forward {:.4g}°, reverse {:.4g}°.".format(state,endpoint_spread("forward"),endpoint_spread("reverse")))
            else:
                self.recommendation=report["recommended"]["gains"];self.trial_context=report["context"]
                self.trial_info.set("{}\nOriginal gains restored. {}\nBaseline: {} | Recommended: {}\n{} trial pairs; lower score is better.".format(report["reason"],state,report["baseline"],self.recommendation,len(report["trials"])))
            self.trial_pick.configure(values=["{}: {} | {:.3g}".format(i+1,tuple(t["gains"]),t["score"]) for i,t in enumerate(report["trials"])],state="readonly")
            self.trial_pick.current(next(i for i,t in enumerate(report["trials"]) if t is report["recommended"]))
            self.trial_export.configure(state="normal");self.draw_trials()
        elif kind in ("Mode","Calibration","Save system settings") or kind.startswith("Apply "):
            self.invalidate_trial("Controller configuration changed")
        if self.recommendation is not None and (not result.get("verified") or result["calibration"] or result["storage"] or data[26] or tuning_context(self.s.full)!=self.trial_context):
            self.invalidate_trial("Controller configuration or feedback changed")
        if kind=="Review PID gains":
            self.copy_reviewed_gains(result)
    def increment_units_changed(self):
        steps=self.increment_unit.get()=="Steps"
        self.increment_choices.configure(values=("1","5","10","25","50","100","200","400") if steps else ("1","5","10","25","45","90","180","360"))
        self.increment_preset.set("10")
        self.s.controls()
    def increment_custom_changed(self,refresh=True):
        if self.increment_custom.get():
            if not self.jog_distance_entry.winfo_manager():self.jog_distance_entry.pack(side="left",before=self.increment_details,padx=3)
        else:self.jog_distance_entry.pack_forget()
        if refresh:self.s.controls()
    def increment_values(self):
        from decimal import Decimal,InvalidOperation
        try:value=Decimal(self.jog_distance.get() if self.increment_custom.get() else self.increment_preset.get())
        except InvalidOperation:raise ValueError("Enter a valid increment")
        if not value.is_finite() or value<=0:raise ValueError("Increment must be positive")
        live=self.s.live
        if not live or not live.get("verified"):raise ValueError("Read controller geometry first")
        geom,micro=live["data"].get(11),self.s.full.get(3)
        ppr=pulses_per_revolution(geom,micro)
        speed,_=self.motion_values()
        if self.increment_unit.get()=="Steps":
            if value!=value.to_integral_value() or value>ppr:raise ValueError("Enter 1–{} whole microstep pulses".format(ppr))
            angle=value*360/Decimal(ppr)
        else:angle=value
        _,count=plan_increment(angle,geom,micro,speed)
        return angle,count,ppr
    def planned_jog_values(self):
        return self.increment_values()[0]
    def independent_ramps(self):
        return bool(self.s.live and self.s.live.get("verified") and (self.s.live.get("extension") or {}).get("independent_ramps"))
    def motion_values(self):
        speed=int(self.speed.get());curve=CURVES.index(self.curve.get());shift=int(self.ramp.get())
        down=shift if self.decel.get()=="Same" else int(self.decel.get())
        if not 1<=speed<=127 or not 0<=shift<=12 or not 0<=down<=12:raise ValueError("Speed 1–127; ramp exponents 0–12.")
        if curve and shift!=down:
            if not self.independent_ramps():raise ValueError("Independent ramps unavailable; select Same deceleration")
            return speed,(curve|128,(shift<<4)|down)
        supported=bool(self.s.live and self.s.live.get("extension"))
        if not supported and hasattr(self.s.client,"profiles_supported"):
            supported=self.s.client.profiles_supported()
        return speed,(curve,shift) if supported else None
    def motion_input_error(self,selected):
        """Local validation only; never poll the controller or change state."""
        if selected<2:return ""
        try:
            if selected==5:
                if not 1<=int(self.a.torque.get())<=1000:raise ValueError("Raw torque demand must be 1–1000")
            else:
                if not 1<=int(self.speed.get())<=127:raise ValueError("Native speed must be 1–127")
            if selected==2:self.increment_values()
            elif selected==5:
                if not 1<=int(self.a.lease.get())<=2000:raise ValueError("Lease must be 1–2000 native ticks")
            elif selected==6:self.motion_values()
        except (ValueError,TypeError,ArithmeticError,KeyError) as exc:return str(exc) or "Invalid motion inputs"
        return ""
    def update_mode_status(self,name):
        active=bool(self.s.live and self.s.live["data"][0]==modes.MODES.index(name))
        selected=self.profile_selected.get(name,"")
        saved=self.library[name].get(selected)
        current=None
        if active and self.baseline is not None:
            try:current=modes.capture(self.baseline)
            except (ValueError,TypeError):pass
        try:draft=self.mode_draft(name)
        except (ValueError,TypeError):draft=None
        edited=self.editor_values(name)!=self.mode_checkpoint.get(name,{})
        named_unsaved=saved is not None and draft!=saved
        status=("Active controller mode. " if active else "Inactive mode. ")
        status+=("No named profile selected." if saved is None else "Profile: "+selected+". " + ("Saved on PC." if current is None else "Matches controller." if saved==current else "Differs from controller."))
        if self.mode_profiles.get(name) is not None:
            status+=" Mode switch restores last applied/captured settings."
        if self.restore_error:status+=" Restore file unavailable; mode switching blocked until repaired and reconnected."
        if self.library_error:status+=" Named library unavailable; original file protected."
        if named_unsaved:status+=" Editor differs from saved named profile."
        if edited:status+=" Unsaved edits."
        elif current is not None and draft==current:status+=" Editor matches controller."
        elif current is not None and draft is not None:status+=" Editor differs from controller."
        if draft is None and any(self.editor_values(name).values()):status+=" Check value ranges."
        self.mode_status[name].set(status)
        self.mark_tab(name,edited or named_unsaved or (draft is not None and current is not None and draft!=current))
        for key,(label,w,live_label,saved_label) in self.mode_rows[name].items():
            actual=current.get(key) if current is not None else None
            stored=saved.get(key) if saved is not None else None
            ref=actual if actual is not None else stored
            if ref is None:ref=self.mode_checkpoint.get(name,{}).get(key)
            self.mark_field(key,self.mode_vars[name][key].get(),ref,label,w)
            live_label.configure(text=display_value(key,actual))
            saved_label.configure(text=display_value(key,stored))
            w.configure(state=("readonly" if key==modes.MODE_KEYS[0] else "normal") if self.s.available() and (not active or (self.baseline is not None and self.s.live["inhibit"] and not self.s.live["data"][24] and not self.s.live["data"][25])) else "disabled")
        available=self.s.available()
        self.update_edit_toolbar()
        library_available=available and not self.library_error
        self.mode_save[name].configure(state="normal" if library_available and draft is not None else "disabled")
        self.profile_pickers[name].configure(state="readonly" if library_available else "disabled",values=tuple(sorted(self.library[name],key=str.casefold)))
        for i,button in enumerate(self.profile_actions[name]):
            button.configure(state="normal" if library_available and (i==0 or selected in self.library[name]) else "disabled")
        live=self.s.live
        can_apply=bool(available and not self.s.cal_busy and active and live.get("verified") and live["inhibit"]==1 and not live["data"][24] and not live["data"][25] and (not live.get("extension") or live["extension"]["gates"]==0) and self.baseline is not None and draft is not None)
        self.mode_apply[name].configure(state="normal" if can_apply else "disabled")
    def editor_values(self,name):
        return {key:var.get() for key,var in self.mode_vars[name].items()}
    def selected_editor(self):
        if not self.setup_tabs.select():return "System"
        return self.editor_tabs.get(self.setup_tabs.select(),"System")
    def update_edit_toolbar(self):
        name=self.selected_editor()
        available=self.s.available()
        self.edit_scope.set("Editing "+name)
        if name=="System":
            target=self.system_undo_values()
            undo=target is not None and self.system_editor_values()!=target and not self.system_conflict
            redo=self.system_redo is not None and not self.system_conflict
        elif name in self.mode_checkpoint:
            undo=self.editor_values(name)!=self.mode_checkpoint[name]
            redo=name in self.mode_redo
        else:undo=redo=False
        self.undo_button.configure(state="normal" if available and undo else "disabled")
        self.redo_button.configure(state="normal" if available and redo else "disabled")
        restore= name in self.mode_checkpoint or (name=="System" and self.system_baseline is not None and not self.system_conflict)
        self.defaults_button.configure(text="Restore "+name+" defaults",state="normal" if available and restore else "disabled")
        self.profile_import.configure(state="normal" if available and name in self.mode_checkpoint else "disabled")
        try:valid=name in self.mode_checkpoint and bool(self.mode_draft(name))
        except (ValueError,TypeError):valid=False
        self.profile_export.configure(state="normal" if available and valid else "disabled")
    def mode_edited(self,name):
        if self.editor_updating:return
        self.mode_redo.pop(name,None)
        self.update_mode_status(name)
        if getattr(self.s,"pages",None) is self:self.s.controls()
    def set_editor(self,name,values,checkpoint=False):
        self.editor_updating=True
        try:
            for key,var in self.mode_vars[name].items():var.set(str(values.get(key,"")))
        finally:self.editor_updating=False
        if checkpoint:
            self.mode_checkpoint[name]=self.editor_values(name)
            self.mode_redo.pop(name,None)
        self.update_mode_status(name)
        if getattr(self.s,"pages",None) is self:self.s.controls()
    def undo_selected(self):
        name=self.selected_editor()
        if name=="System":self.undo_system()
        elif name in self.mode_checkpoint:self.undo_mode(name)
    def redo_selected(self):
        name=self.selected_editor()
        if name=="System":self.redo_system()
        elif name in self.mode_checkpoint:self.redo_mode(name)
    def defaults_selected(self):
        name=self.selected_editor()
        if name=="System":self.defaults_system()
        elif name in self.mode_checkpoint:self.defaults_mode(name)
    def undo_mode(self,name):
        if not self.s.available() or self.editor_values(name)==self.mode_checkpoint[name]:return
        self.mode_redo[name]=self.editor_values(name)
        self.set_editor(name,self.mode_checkpoint[name])
        self.a.message.set(name+" edits undone. No controller writes.")
    def redo_mode(self,name):
        if not self.s.available() or name not in self.mode_redo:return
        self.set_editor(name,self.mode_redo.pop(name))
        self.a.message.set(name+" edits restored. No controller writes.")
    def defaults_mode(self,name):
        if not self.s.available():return
        self.mode_checkpoint[name]=self.editor_values(name)
        self.mode_redo.pop(name,None)
        self.set_editor(name,modes.factory_defaults())
        self.a.message.set("Factory defaults loaded for "+name+". Review, then apply or save. No controller writes.")
    def activate_mode(self,name):
        self.a.mode_choice.set(name);self.s.apply_mode()
    def capture_mode(self,name):
        if self.s.live is None or self.s.live["data"][0]!=modes.MODES.index(name):return
        edited=self.mode_has_unsaved(name)
        self.s.action("Capture "+name,lambda c:None,"Replace unsaved "+name+" edits with current controller settings?" if edited else None,full=True)
    def mode_draft(self,name):
        return modes.validate_mode({k:int(v.get()) for k,v in self.mode_vars[name].items()})
    def profile_name_dialog(self,title,initial=""):
        return simpledialog.askstring(title,"Profile name",initialvalue=initial,parent=self.a.root)
    def persist_library(self,library):
        if self.library_error:raise ValueError("Named library unavailable; repair or move the file, then reconnect")
        modes.save_library(self.library_file,library,expected=self.library)
        self.library=library
    def seed_live_profile(self,name,values):
        # Do not silently apply a named or default profile. Prefer the
        # actual live values; retain a matching named profile when possible.
        previous=self.profile_selected.get(name)
        match=previous if self.library[name].get(previous)==values else next((k for k,v in self.library[name].items() if v==values),"")
        self.profile_selected[name]=match;self.profile_names[name].set(match)
        self.set_editor(name,values,checkpoint=True)
    def choose_library(self,name,profile):
        self.profile_selected[name]=profile;self.profile_names[name].set(profile)
        self.set_editor(name,self.library[name].get(profile,{}),checkpoint=True)
    def mode_has_unsaved(self,name):
        if self.editor_values(name)!=self.mode_checkpoint[name]:return True
        saved=self.library[name].get(self.profile_selected[name])
        if saved is None:return False
        try:return self.mode_draft(name)!=saved
        except (ValueError,TypeError):return True
    def unsaved_sections(self):
        sections=["System"] if self.system_dirty() or self.system_conflict else []
        return sections+[name for name in modes.MODES if self.mode_has_unsaved(name)]
    def invalidate_settings_baseline(self):
        for label in self.factory_readback.values():label.configure(text="—")
        if self.system_dirty() or self.system_conflict:
            self.system_conflict=True
        self.baseline=None;self.system_baseline=None
    def confirm_replace(self,name):
        return not self.mode_has_unsaved(name) or messagebox.askyesno(
            "Replace edits","Discard unsaved "+name+" edits?",parent=self.a.root)
    def select_named(self,name):
        chosen=self.profile_names[name].get()
        if not self.s.available() or chosen not in self.library[name] or not self.confirm_replace(name):
            self.profile_names[name].set(self.profile_selected[name]);return
        self.choose_library(name,chosen)
        self.a.message.set("Loaded "+chosen+" into "+name+" editor. Apply to change controller settings.")
    def new_named(self,name):
        if not self.s.available() or not self.confirm_replace(name):return
        label=self.profile_name_dialog("New "+name+" profile")
        if label is None or not self.s.available():return
        try:
            label=modes.validate_name(label,self.library[name])
            library=modes.copy_library(self.library)
            library[name][label]=modes.factory_defaults()
            self.persist_library(library);self.choose_library(name,label)
            self.a.message.set("Created "+label+" from factory defaults. No controller writes.")
        except (ValueError,OSError) as exc:self.a.message.set(str(exc))
    def rename_named(self,name):
        old=self.profile_selected[name]
        if not self.s.available() or old not in self.library[name]:return
        label=self.profile_name_dialog("Rename "+name+" profile",old)
        if label is None or label.strip()==old or not self.s.available():return
        try:
            label=modes.validate_name(label,self.library[name])
            library=modes.copy_library(self.library);library[name][label]=library[name].pop(old)
            self.persist_library(library)
            self.profile_selected[name]=label;self.profile_names[name].set(label);self.update_mode_status(name)
        except (ValueError,OSError) as exc:self.a.message.set(str(exc))
    def delete_named(self,name):
        old=self.profile_selected[name]
        if not self.s.available() or old not in self.library[name]:return
        if not messagebox.askyesno("Delete profile","Delete "+old+" from the PC library? Current controller settings are unchanged.",parent=self.a.root):return
        if not self.s.available():return
        try:
            library=modes.copy_library(self.library);del library[name][old]
            if not library[name]:library[name]["Default"]=modes.factory_defaults()
            self.persist_library(library)
            self.profile_selected[name]="";self.profile_names[name].set("")
            self.update_mode_status(name)
        except (ValueError,OSError) as exc:self.a.message.set(str(exc))
    def save_as_named(self,name):
        if not self.s.available():return
        try:
            values=self.mode_draft(name);label=self.profile_name_dialog("Save "+name+" profile as")
            if label is None or not self.s.available():return
            label=modes.validate_name(label,self.library[name])
            library=modes.copy_library(self.library);library[name][label]=values
            self.persist_library(library);self.choose_library(name,label)
            self.a.message.set(label+" saved locally. No controller writes.")
        except (ValueError,OSError) as exc:self.a.message.set(str(exc))
    def save_mode(self,name):
        if not self.s.available():return
        try:
            values=self.mode_draft(name)
            label=self.profile_selected[name]
            if not label:
                label=self.profile_name_dialog("Save "+name+" profile")
                if label is None or not self.s.available():return
                label=modes.validate_name(label,self.library[name])
            library=modes.copy_library(self.library);library[name][label]=values
            self.persist_library(library)
            self.profile_selected[name]=label;self.profile_names[name].set(label)
            self.mode_checkpoint[name]=self.editor_values(name)
            self.mode_redo.pop(name,None)
            self.update_mode_status(name);self.a.message.set(label+" saved locally. Apply explicitly to change controller settings.")
        except (ValueError,OSError) as exc:self.a.message.set(str(exc))
    def apply_mode_profile(self,name):
        try:
            values=self.mode_draft(name);baseline=modes.capture(self.baseline)
            target=modes.MODES.index(name)
            if self.s.live["data"][0]!=target:raise ValueError("Select "+name+" first")
        except (ValueError,TypeError,KeyError) as exc:self.a.message.set(str(exc));return
        self.s.action("Apply "+name+" profile",lambda c:modes.apply_mode(c,target,values,baseline,self.s.cancel,self.s.progress),
            full=True)
    def switch_mode(self,client,target,profiles,location,cancel):
        return modes.switch(client,target,profiles,cancel,location,self.s.progress)
    def system_dirty(self):
        return self.system_baseline is not None and any(var.get()!=str(self.system_baseline.get(key)) for key,var in self.fields.items())
    def update_system_note(self):
        if self.system_conflict:note="Controller settings changed. Read current settings before applying edits."
        elif self.system_baseline is None:note="Read current system settings."
        elif self.system_dirty():note="Unsaved edits. Apply verifies shutdown, writes the settings and leaves output disabled."
        elif self.s.live and not self.s.live.get("inhibit"):note="Edit the System settings, then Apply to disable output safely and write them. Profile tabs still require Disable before editing active motor parameters."
        else:note="Editor matches the last controller readback."
        self.system_edit_note.set(note)
        self.mark_tab("System",self.system_dirty() or self.system_conflict)
        for key,(label,w,readout) in self.system_rows.items():
            current=self.system_baseline.get(key) if self.system_baseline is not None else None
            self.mark_field(key,self.fields[key].get(),current,label,w)
            readout.configure(text=display_value(key,current))
        self.update_edit_toolbar()
    def system_edited(self):
        if self.editor_updating:return
        self.system_redo=None
        self.update_system_note()
        if getattr(self.s,"pages",None) is self:self.s.controls()
    def restore_system(self,values):
        self.editor_updating=True
        try:
            for key,var in self.fields.items():
                v=values[key] if values is not None else None
                var.set("" if v is None else str(v))
                if key in self.system_displays:
                    shown,choices=self.system_displays[key]
                    shown.set(next((label for label,index in choices.items() if str(index)==str(v)),""))
        finally:self.editor_updating=False
        self.update_system_note()
    def system_editor_values(self):
        return {key:var.get() for key,var in self.fields.items()}
    def system_undo_values(self):
        if self.system_undo_target is not None:return self.system_undo_target
        if self.system_baseline is None:return None
        return {key:str(self.system_baseline[key]) for key in self.fields}
    def defaults_system(self):
        if not self.s.available() or self.system_conflict or self.system_baseline is None:return
        # Restore only visible shared fields; preserve protection and the
        # hidden factory OLED sleep value.
        values={"Microsteps (1–256)":16,"EN (0=L, 1=H, 2=Hold)":0,
                "Direction (0=CW, 1=CCW)":0,"Interpolation (0=off, 1=on)":1,
                "Protection (1=on)":self.system_baseline["Protection (1=on)"]}
        self.system_undo_target=self.system_editor_values()
        self.system_redo=None
        self.restore_system(values)
        self.a.message.set("System defaults loaded; protection preserved. Review and Apply to write changes.")
    def undo_system(self):
        target=self.system_undo_values()
        if self.s.available() and not self.system_conflict and target is not None and self.system_editor_values()!=target:
            self.system_redo=self.system_editor_values()
            self.restore_system(target)
            self.a.message.set("System edits undone. No controller writes.")
    def redo_system(self):
        if self.s.available() and not self.system_conflict and self.system_redo is not None:
            values=self.system_redo;self.system_redo=None
            self.restore_system(values)
            self.a.message.set("System edits restored. No controller writes.")
    def draft(self):
        if self.system_conflict:raise ValueError("Read current settings before applying edits")
        if self.system_baseline is None:raise ValueError("Read current system settings first")
        values=dict(self.system_baseline)
        values.update({key:int(var.get()) for key,var in self.fields.items()})
        return validate_system(values,self.system_baseline,allow_protection_off=True)
    def reload(self):
        self.s.action("Read settings",lambda c:None,"Replace unsaved system edits with current settings?" if self.system_dirty() or self.system_conflict else None,full=True)
    def apply(self):
        if not self.system_can_apply():
            self.a.message.set("Stop motion and read valid settings before applying changes.");return
        try:draft=self.draft();baseline=dict(self.system_baseline)
        except (ValueError,TypeError) as exc:self.a.message.set(str(exc));return
        live=self.s.live
        needs_shutdown=not live.get("inhibit") or bool(live["data"].get(24)) or bool((live.get("extension") or {}).get("gates"))
        protection_off=draft["Protection (1=on)"]==0 and baseline["Protection (1=on)"]==1
        prompt=[]
        if needs_shutdown:
            prompt.append("Apply will release holding torque and inhibit output. Support the load and ensure it cannot move when released. Output stays disabled until you explicitly enable it.")
        if draft["EN (0=L, 1=H, 2=Hold)"]==2 and baseline["EN (0=L, 1=H, 2=Hold)"]!=2:
            prompt.append("EN Hold ignores the external enable pin after output is armed.")
        if protection_off:
            prompt.append("Turning stall protection Off disables a safety feature in standalone operation, including after a restart. Studio will refuse to arm protected motion until protection is On. Only continue with the motor unloaded and an independent power cutoff.")
        def work(c):
            if self.s.cancel.is_set():raise ValueError("Settings apply cancelled")
            if needs_shutdown:c.stop_disable()
            c.disabled()
            if self.s.cancel.is_set():raise ValueError("Settings apply cancelled; output remains disabled")
            if protection_off:
                return c.apply_system_settings(draft,baseline,self.s.cancel,self.s.progress,allow_protection_off=True)
            return c.apply_system_settings(draft,baseline,self.s.cancel,self.s.progress)
        self.s.action("Save system settings",work,"\n\n".join(prompt)+"\n\nApply these changes?" if prompt else None,True)
    def import_selected(self):
        name=self.selected_editor()
        if name not in modes.MODES or not self.s.available():return
        path=filedialog.askopenfilename(parent=self.a.root,filetypes=[("Mode profile","*.json")])
        if not path or not self.s.available() or self.selected_editor()!=name:return
        try:
            with open(path,encoding="utf-8") as stream:values=modes.parse_export(stream.read(16385),name)
            self.mode_checkpoint[name]=self.editor_values(name)
            self.mode_redo.pop(name,None)
            self.set_editor(name,values)
            self.a.message.set(name+" profile imported into editor. Apply or save when ready.")
        except (OSError,ValueError) as exc:self.a.message.set(str(exc))
    def export_selected(self):
        name=self.selected_editor()
        if name not in modes.MODES or not self.s.available():return
        try:content=modes.export_text(name,self.mode_draft(name))
        except (ValueError,TypeError) as exc:self.a.message.set(str(exc));return
        path=filedialog.asksaveasfilename(parent=self.a.root,initialfile=name.lower()+"-profile.json",defaultextension=".json",filetypes=[("Mode profile","*.json")])
        if not path:return
        try:
            with open(path,"w",encoding="utf-8") as stream:stream.write(content)
            self.a.message.set(name+" editor profile exported.")
        except OSError as exc:self.a.message.set(str(exc))
    def read_electrical_reference(self):
        if not self.s.live or self.s.live["data"][25] or self.s.velocity is not None:return
        self.s.action("Electrical reference",controller_native.read_current_reference)
    def invalidate_trial(self,reason):
        if self.recommendation is not None:
            self.recommendation=None;self.trial_context=None
            self.trial_info.set(reason+"; run fresh trials before copying gains. Previous graphs remain available for review.")
    def recommendation_valid(self):
        return bool(self.recommendation is not None and self.trial_context is not None and self.baseline is not None and self.s.live and self.s.live.get("verified") and self.s.live["data"][0]==2 and tuning_context(self.s.full)==self.trial_context)
    def draw_trials(self):
        report=self.trial_report;index=self.trial_pick.current()
        if report is None or index<0:
            self.trial_canvas.delete("all")
            self.trial_canvas.create_text(15,15,text="Run a performance test or automatic tuning to measure the motor response.\nThe target and actual curves will be shown here.",anchor="nw",fill="#aebaca",width=max(180,self.trial_canvas.winfo_width()-30))
            return
        direction=self.trial_direction.get();view=self.trial_view.get()
        pid_comparison.draw(self.trial_canvas,report,index,direction,view)
        base=report["trials"][0][direction.lower()];selected=report["trials"][index][direction.lower()]
        self.trial_stats.set("RMS error {:.3g}° → {:.3g}° | Overshoot {:.3g}° → {:.3g}° | Settle {:.3g}s → {:.3g}s | Raw RMS demand {:.3g} → {:.3g}".format(base["rms_error"]*360/65536,selected["rms_error"]*360/65536,base["overshoot"]*360/65536,selected["overshoot"]*360/65536,base["settle_s"],selected["settle_s"],base["rms_demand"],selected["rms_demand"]))
    def export_trials(self):
        if self.trial_report is None:return
        path=filedialog.asksaveasfilename(parent=self.a.root,initialfile="pid-trials.csv",defaultextension=".csv",filetypes=[("Trial samples","*.csv")])
        if not path:return
        try:
            with open(path,"w",newline="",encoding="utf-8") as stream:pid_comparison.export(stream,self.trial_report)
        except OSError as exc:self.a.message.set(str(exc))
    def apply_pid_gains(self):
        if not self.s.live or self.s.live["data"][0] not in (1,2) or self.baseline is None:return
        name=modes.MODES[self.s.live["data"][0]]
        try:
            current=modes.capture(self.baseline);draft=self.mode_draft(name)
            if any(draft[k]!=current[k] for k in current if k not in ("Kp raw","Ki raw","Kd raw")):
                raise ValueError("Other mode settings have pending changes. Apply or discard those in Motor setup first.")
        except (ValueError,TypeError,KeyError) as exc:self.a.message.set(str(exc));return
        self.apply_mode_profile(name)
    def tuning_blocker(self,disabled):
        live=self.s.live
        if self.s.cal_busy:return "Calibration in progress."
        if not live or not live.get("verified"):return "Controller status unavailable; reconnect or refresh."
        d=live["data"]
        if d[0]!=2:return "Automatic tuning requires UART mode. Switch mode in Motor setup; manual FOC gains remain available."
        if not self.s.available():return "Controller busy."
        if live.get("storage") or live.get("calibration"):return "Resolve storage or calibration fault first."
        if d.get(26) or d.get(39):return "Resolve the active stall or startup fault first."
        if d.get(34) or any(d.get(i)!=1 for i in (35,36,37)):return "Complete encoder calibration before tuning."
        if d.get(7)!=1:return "Enable stall protection in System settings."
        if d.get(19)!=65535:return "Disable stored startup motion before tuning."
        held=self.can_restore_hold()
        if live.get("owner")!=1 or not (disabled and d.get(31)==0 or held):return "Establish PC ownership and verify stationary UART hold or inhibited output."
        pending=self.pending_controller_edits()
        if pending:return pending
        if not live.get("trial_supported"):return "RAM-only gain trials unavailable on this firmware. Manual gains remain available."
        if self.s.full.get(21) in (None,0):return "Read settings and verify a nonzero Kp before tuning."
        if not 0<(self.s.full.get(13) or 0)<=1200:return "Set a valid PWM limit before tuning."
        return ""
    def can_restore_hold(self):
        live=self.s.live
        if not live or not live.get("verified") or live["owner"]!=1 or live["inhibit"]:return False
        d=live["data"];ext=live.get("extension") or {}
        return d[0]==2 and d[24]==1 and d[25]==0 and d[31]==1 and ext.get("gates")==3 and self.s.speed is not None and abs(self.s.speed)<64
    def start_tune(self,performance=False):
        live=self.s.live
        disabled=bool(live and live.get("verified") and live["inhibit"] and not live["data"][24] and not live["data"][25] and (live.get("extension") or {}).get("gates")==0)
        reason=self.tuning_blocker(disabled)
        if reason:self.a.message.set(reason);return
        objective=self.objective.get();depth="Performance" if performance else self.depth.get()
        pairs=3 if performance else 5 if depth=="Quick" else 10
        restore=self.can_restore_hold()
        kind="Performance test" if performance else "PID trial"
        prompt="Run up to {} pairs of 10-degree forward/reverse movements? Confirm an unloaded, secured motor, current-limited supply, clearance and independent cutoff. Disable cancels. ".format(pairs)
        prompt+=("Gains remain unchanged. " if performance else "Original gains are restored. ")
        prompt+=("Previous stationary hold will be restored only on successful completion." if restore else "Output remains disabled when complete.")
        if self.s.action(kind,lambda c:run_session_trials(c,objective,self.s.cancel,progress=self.s.progress,depth=depth,restore_hold=restore),prompt,True):
            self.recommendation=None;self.trial_report=None;self.trial_context=None
            self.trial_pick.configure(state="disabled",values=());self.trial_pick.set("");self.trial_canvas.delete("all");self.trial_export.configure(state="disabled")
            self.trial_stats.set("Measured host response; not control-rate telemetry.")
            self.trial_info.set("Running bounded performance measurements; gains unchanged." if performance else "Running bounded tuning trials; original gains will be restored.")
            self.s.controls()
    def use_gains(self):
        if not self.recommendation_valid() or not self.s.ready() or not self.s.live["inhibit"] or self.s.live["data"][24]:return
        if not self.confirm_replace("UART"):return
        self.s.action("Review PID gains",lambda c:None,full=True)
    def copy_reviewed_gains(self,result):
        if not self.recommendation_valid() or len(result["data"])!=len(FIELDS) or not result["inhibit"] or result["data"][24] or result["data"][25] or result["owner"]!=1:
            self.invalidate_trial("Fresh readback does not match the tested configuration");return
        try:values=modes.capture(self.baseline)
        except (ValueError,TypeError) as exc:self.a.message.set(str(exc));return
        self.mode_checkpoint["UART"]=self.editor_values("UART")
        self.mode_redo.pop("UART",None)
        values.update(zip(("Kp raw","Ki raw","Kd raw"),self.recommendation))
        self.set_editor("UART",values)
        self.navigate("PID tuning")
        self.a.message.set("Recommended gains loaded into the shared UART editor. Review and Apply PID gains.")
    def bind_graph_canvas(self,cv):
        cv.bind("<Configure>",lambda _:self.s.graph())
        cv.bind("<Map>",lambda _:self.s.graph())
        cv.bind("<Motion>",lambda event:native_graph.cursor(cv,event))
        cv.bind("<Leave>",lambda _:cv.delete("cursor"))
    def popout_graph(self,view):
        existing=self.graph_popouts.get(view)
        if existing and existing[0].winfo_exists():
            existing[0].lift();return
        win=tk.Toplevel(self.a.root);win.title(view+" — Live graph");win.geometry("850x520")
        caption=tk.StringVar(value="Waiting for samples");stats=tk.StringVar(value="")
        if view==current_vector.VIEW:self.build_vector_controls(win,include_range=True)
        ttk.Label(win,textvariable=caption,padding=8).pack(fill="x")
        cv=tk.Canvas(win,background="#151a21",highlightthickness=0);cv.pack(fill="both",expand=True,padx=8)
        ttk.Label(win,textvariable=stats,padding=8,justify="left").pack(fill="x")
        self.bind_graph_canvas(cv)
        self.graph_popouts[view]=(win,cv,caption,stats)
        def close():
            self.graph_popouts.pop(view,None);win.destroy()
        win.protocol("WM_DELETE_WINDOW",close)
        self.s.graph()
    def build_vector_controls(self,parent,include_range=True,popout=False):
        opt=self.graph_options[current_vector.VIEW]
        bar=ttk.Frame(parent);bar.pack(fill="x",pady=3)
        if include_range:
            ttk.Label(bar,text="Trail window").pack(side="left")
            pick=ttk.Combobox(bar,textvariable=opt["range"],values=preferences.RANGES,state="readonly",width=7)
            pick.pack(side="left",padx=3);pick.bind("<<ComboboxSelected>>",lambda _:self.s.graph())
        ttk.Label(bar,text="Radius").pack(side="left")
        scale=ttk.Combobox(bar,textvariable=opt["vector_scale"],values=current_vector.SCALES,state="readonly",width=11)
        scale.pack(side="left",padx=3);scale.bind("<<ComboboxSelected>>",lambda _:self.s.graph())
        entry=ttk.Entry(bar,textvariable=opt["radius"],width=7)
        entry.pack(side="left",padx=3);entry.bind("<Return>",lambda _:self.s.graph())
        tooltip(entry,"Fixed radius in raw counts; Auto ignores this value. Same scale on both axes.")
        ttk.Button(bar,text="Apply",command=self.s.graph).pack(side="left")
        bar2=ttk.Frame(parent);bar2.pack(fill="x",pady=2)
        ttk.Label(bar2,text="Trail").pack(side="left")
        trail=ttk.Combobox(bar2,textvariable=opt["trail"],values=current_vector.TRAILS,state="readonly",width=14)
        trail.pack(side="left",padx=3);trail.bind("<<ComboboxSelected>>",lambda _:self.s.graph())
        ttk.Checkbutton(bar2,text="Rings",variable=opt["rings"],command=self.s.graph).pack(side="left",padx=4)
        if popout:ttk.Button(bar2,text="Pop out",command=lambda:self.popout_graph(current_vector.VIEW)).pack(side="right")
        if include_range:
            ttk.Label(parent,text="ADC vector uses startup offsets and raw counts. Host samples are not simultaneous.",wraplength=620).pack(anchor="w",pady=3)
        return {"vector_scale":scale,"radius":entry,"trail":trail}
    def build_graph_controls(self,parent,view):
        if view==current_vector.VIEW:
            self.graph_axis_widgets[view]=self.build_vector_controls(parent,popout=True)
            return
        opt=self.graph_options[view]
        bar=ttk.Frame(parent);bar.pack(fill="x",pady=3)
        ttk.Label(bar,text="Time window").pack(side="left")
        pick=ttk.Combobox(bar,textvariable=opt["range"],values=preferences.RANGES,state="readonly",width=8)
        pick.pack(side="left",padx=4);pick.bind("<<ComboboxSelected>>",lambda _:self.s.graph())
        ttk.Label(bar,text="Y scale").pack(side="left")
        scale=ttk.Combobox(bar,textvariable=opt["scale"],values=native_graph.SCALE_MODES,state="readonly",width=14)
        scale.pack(side="left",padx=4)
        ttk.Button(bar,text="Pop out",command=lambda:self.popout_graph(view)).pack(side="right")
        tooltip(scale,"Auto fits the samples; Include zero includes zero; Minimum span limits magnification; Manual range fixes bounds.")
        axis=ttk.Frame(parent);axis.pack(fill="x")
        span=ttk.Frame(axis);limits=ttk.Frame(axis)
        ttk.Label(span,text="Minimum span").pack(side="left")
        ttk.Entry(span,textvariable=opt["span"],width=9).pack(side="left",padx=4)
        for label,key in (("Minimum","lower"),("Maximum","upper")):
            ttk.Label(limits,text=label).pack(side="left")
            ttk.Entry(limits,textvariable=opt[key],width=9).pack(side="left",padx=4)
        def refresh_scale(event=None):
            span.pack_forget();limits.pack_forget()
            if opt["scale"].get()=="Minimum span":span.pack(side="left")
            elif opt["scale"].get()=="Manual range":limits.pack(side="left")
            self.s.graph()
        ttk.Button(span,text="Apply",command=self.s.graph).pack(side="left")
        ttk.Button(limits,text="Apply",command=self.s.graph).pack(side="left")
        scale.bind("<<ComboboxSelected>>",refresh_scale)
        self.graph_axis_widgets[view]={"scale":scale,"span":span,"limits":limits}
        if view in ("Position","Error"):
            unitsbar=ttk.Frame(parent);unitsbar.pack(fill="x",pady=3)
            ttk.Label(unitsbar,text="Units").pack(side="left")
            picker=ttk.Combobox(unitsbar,textvariable=opt["unit"],values=units.UNITS,state="readonly",width=13)
            picker.pack(side="left",padx=4)
            lead=ttk.Frame(unitsbar)
            ttk.Label(lead,text="Travel / rev (mm)").pack(side="left")
            ttk.Entry(lead,textvariable=self.a.travel_per_rev,width=8).pack(side="left",padx=4)
            ttk.Button(lead,text="Apply",command=self.s.graph).pack(side="left")
            def units_changed(event=None):
                lead.pack_forget()
                if opt["unit"].get() in ("Millimeters","Inches"):lead.pack(side="left")
                opt["scale"].set("Auto");refresh_scale()
            picker.bind("<<ComboboxSelected>>",units_changed)
            self.graph_axis_widgets[view].update(unit=picker,lead=lead)
            if opt["unit"].get() in ("Millimeters","Inches"):lead.pack(side="left")
    def graph_tab_changed(self):
        view=self.graph_tab_names.get(self.graph_tabs.select(),"Position")
        _,self.trace_canvas,self.trace_caption,self.trace_stats=self.graph_cards[view]
        self.s.graph()
    def graph_targets(self,view=None):
        targets=[]
        for name,(card,cv,caption,stats) in self.graph_cards.items():
            if cv.winfo_ismapped():targets.append((name,cv,caption,stats))
        for name,(win,cv,caption,stats) in list(self.graph_popouts.items()):
            if win.winfo_exists():
                if cv.winfo_ismapped():targets.append((name,cv,caption,stats))
            else:self.graph_popouts.pop(name,None)
        return targets
    def update_graph_controls(self):
        # The vector controls appear only with the vector selected.
        if self.a.graph_view.get()==current_vector.VIEW:
            if not self.vector_dashboard.winfo_manager():self.vector_dashboard.pack(fill="x",before=self.a.graph)
        else:self.vector_dashboard.pack_forget()
    def close(self):
        for win,_,_,_ in self.graph_popouts.values():
            if win.winfo_exists():win.destroy()
        self.graph_popouts.clear()
        self.vector_dashboard.destroy()
        if self.current_cal_window is not None and self.current_cal_window.winfo_exists():self.current_cal_window.destroy()
        if self.console_window is not None and self.console_window.winfo_exists():self.console_window.destroy()
        for var,token in self.motion_traces:var.trace_remove("write",token)
        self.planner.close()
        self.planner.frame.destroy()
        self.jog_row.destroy()
        self.motion_row.destroy()
        self.s.motion_selector.destroy()
        for widget,label in self.old_labels:widget.configure(text=label)
        for widget,pack in self.quick_children:
            widget.pack(**{k:v for k,v in pack.items() if k!="in"})
        for frame in self.frames.values():frame.destroy()
        a=self.a
        # Restore the archived UI's navigation, without enabling its protocol.
        a.workspace_buttons["Travel limits"].pack_forget()
