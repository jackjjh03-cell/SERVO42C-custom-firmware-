"""OpenSERVO42C Studio development interface (Python 3.8 / Tk 8.6)."""
import csv
import struct
import time
import traceback
import tkinter as tk
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from tkinter import ttk, messagebox, filedialog
from . import protocol as p
from .client import ControllerClient, MODE_NAMES, LinkError, DeviceRejected, WRITE_FORMATS, NO_PAYLOAD
from .session import probe
from .controller_dashboard import (
    NativeDashboard, open_controller, open_serial_port, open_shared_controller, NATIVE_BAUDS, NATIVE_ADDRESSES,
)
from .controller_windows import ControllerWindows
from . import native_graph, plot_lines, theme
from . import preferences
from .tuning import analyze
from .tuning_trials import PROFILES, rank_trials
from .gain_search import suggest
from .trial_capture import begin_trial, finish_trial, inspect_trial, apply_trial_gains
from .sweep import Sweep
from .settings_review import SettingsReview
from .traffic import TrafficLog, export as export_traffic, NAMES
from . import console
from .console_ui import ConsolePanel
from .factory_calibration import load_factory_calibration
from .lut_transfer import LutTransfer
from . import profiles, units, diagnostics as diagnostic_report, visuals, commissioning, config_units
from .presentation import (MODE_LABELS, MODE_FAMILIES, UART_MODES, MODE_DESCRIPTIONS,
                           mode_id, mode_selection, visible_motion_rows,
                           drive_summary, metric_values, relative_target)

GROUPS = (
    ("Protection", p.GET_CONFIG, p.SET_CONFIG, ("Following error (counts)", "Stall error (counts)", "Stall speed (counts/s)", "Stall load (permille)", "Fault dwell (ms)", "Clear dwell (ms)", "Policy (0 monitor, 1 warn, 2 protect)")),
    ("PID", p.GET_PID, p.SET_PID, ("Kp (Q12)", "Ki (Q12)", "Kd (Q12)", "Deadband (counts)", "Output limit")),
    ("Motion", p.GET_MOTION, p.SET_MOTION, ("Speed (counts/s)", "Acceleration (counts/s²)", "Deceleration (counts/s²)", "Jerk (counts/s³)", "Curve (0 trapezoid, 1 S)")),
    ("Drive", p.GET_DRIVE, p.SET_DRIVE, ("Microsteps", "Max encoder delta", "Phase current (raw)", "Current gain (Q11)", "PWM compare limit", "Geometry (25 or 50)", "Reverse (0 or 1)", "Trip current (raw)", "Enable mode (0 low, 1 high, 2 hold)")),
    ("Travel", p.GET_LIMITS, p.SET_LIMITS, ("Minimum (counts)", "Maximum (counts)", "Enabled (0 or 1)")),
)
FAULTS = ("Stall", "Following error", "Travel", "Encoder", "Electrical", "Timing", "Reference")


def fault_names(mask):
    names = [name for i, name in enumerate(FAULTS) if mask & (1 << i)]
    if mask & ~127:
        names.append("Unknown 0x{:X}".format(mask & ~127))
    return ", ".join(names) or "None"


class Studio:
    def __init__(self, root, opener=ControllerClient.open, preferences_path=None, native_opener=open_controller,
                 controller_windows=None, controller_number=1):
        self.root, self.opener = root, opener
        self.controller_windows=controller_windows;self.controller_number=controller_number;self.serial_port=None
        self.shared_endpoint=None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.client = None  # accessed by serial worker only
        self.traffic=TrafficLog()
        self.console_window=None
        self.traffic_status=None
        self.connected = False
        self.link_uncertain=False; self.recovery=None
        self.last_diagnostic_error='None recorded'; self.last_diagnostic_report=''; self.last_live_report=''
        self.preferences_path=preferences_path or preferences.path()
        prefs=preferences.load(self.preferences_path)
        self.ui_preferences=prefs
        self.future = None
        self.pending = None
        self.reopen_pending=False;self.disconnect_pending=False
        self.cancel_trial = Event()
        self.cancel_calibration = Event()
        self.closing = False
        self.ui_error_path=self.preferences_path.with_name('studio-error.log')
        self.last_connection_error=''
        self.last_native_attempt='No connection attempted in this session.'
        self.last_native_errors=()
        root.report_callback_exception=self.log_ui_exception
        self.snapshot = None
        self.history = deque(maxlen=1200)
        self.config_vars = []
        self.settings_review=SettingsReview();self.settings_notes={};self.settings_inline={}
        self.start = time.monotonic()
        root.title("OpenSERVO42C Studio")
        root.geometry("{}x{}".format(min(prefs["window_width"], max(700, root.winfo_screenwidth()-40)), min(prefs["window_height"], max(480, root.winfo_screenheight()-100))))
        theme.install(root)
        self.port = tk.StringVar(value="")
        self.connection_text = tk.StringVar(value="DISCONNECTED")
        self.factory_window = None
        self.native = None
        self.native_opener = native_opener
        self.native_baud = tk.StringVar(value=prefs.get("baud", "115200"))
        self.native_address = tk.StringVar(value=prefs.get("address", "E0"))
        self.shared_uart=tk.BooleanVar(value=False)
        if self.controller_windows is not None:
            self.port.trace_add("write",self.update_controller_title)
            self.native_address.trace_add("write",self.update_controller_title)
            self.update_controller_title()

        # Port controls come first in keyboard traversal.
        connection_bar = ttk.Frame(root, style="Chrome.TFrame", padding=(14,2,14,10))
        bar = ttk.Frame(connection_bar, style="Chrome.TFrame")
        masthead = ttk.Frame(root, style="Chrome.TFrame", padding=(14,10,14,6))
        masthead.pack(fill="x")
        ttk.Label(masthead, text="OpenSERVO42C Studio", style="Brand.Chrome.TLabel").pack(side="left")
        connection = ttk.Label(masthead, textvariable=self.connection_text, style="Connection.Chrome.TLabel")
        connection.pack(side="left", padx=(12,4))
        def update_connection_style(*_):
            state = self.connection_text.get()
            style = "Connection.Chrome.TLabel"
            if state in ("CONNECTED", "DEMO · SIMULATED"):
                style = "Online." + style
            elif state != "DISCONNECTED":
                style = "Attention." + style
            if connection.cget("style") != style:
                connection.configure(style=style)
        self.connection_text.trace_add("write", update_connection_style)
        self.connect_button = ttk.Button(masthead, text="Connect controller", command=self.connect_native, style="Primary.TButton")
        self.disconnect_button = ttk.Button(masthead, text="Disconnect", command=self.disconnect)
        ttk.Button(masthead, text="Disable output", command=self.disable, style="Stop.TButton").pack(side="right")
        self.disconnect_button.pack(side="right", padx=(4,12))
        self.connect_button.pack(side="right")

        connection_bar.pack(fill="x")
        ttk.Label(bar, text="Serial port", style="Chrome.TLabel").pack(side="left")
        self.port_picker = ttk.Combobox(bar, textvariable=self.port, width=15)
        self.port_picker.pack(side="left", padx=(6,4))
        ttk.Button(bar, text="Refresh ports", command=self.refresh_ports).pack(side="left", padx=(0,12))
        ttk.Label(bar, text="Baud", style="Chrome.TLabel").pack(side="left")
        self.baud_picker = ttk.Combobox(bar, textvariable=self.native_baud, values=NATIVE_BAUDS, state="readonly", width=9)
        self.baud_picker.pack(side="left", padx=(6,12))
        ttk.Label(bar, text="Address", style="Chrome.TLabel").pack(side="left")
        self.address_picker = ttk.Combobox(bar, textvariable=self.native_address, values=NATIVE_ADDRESSES, state="readonly", width=4)
        self.address_picker.pack(side="left", padx=6)
        if self.controller_windows is not None:
            windows_bar=ttk.Frame(connection_bar,style="Chrome.TFrame")
            self.new_controller_button=ttk.Button(windows_bar,text="New controller window",command=lambda:self.controller_windows.open(self))
            self.new_controller_button.pack(side="left")
            self.shared_uart_picker=ttk.Checkbutton(windows_bar,text="Shared adapter",variable=self.shared_uart,command=self.show_shared_uart_hint)
            self.shared_uart_picker.pack(side="left",padx=(8,0))
            theme.wrap_control_groups(connection_bar,bar,windows_bar)
            windows_bar.grid(row=1,column=0,sticky="w",pady=(3,0))
        else:bar.pack(fill="x")
        ttk.Separator(root).pack(fill="x")
        self.message = tk.StringVar(value="Disconnected — use an independent hardware stop.")
        footer=ttk.Frame(root,style="Chrome.TFrame",padding=(6,2));footer.pack(side="bottom",fill="x")
        # Reserve two lines for changing status text. Starting a jog must
        # not change footer height and shift the controls under the pointer.
        status_slot=ttk.Frame(footer,style="Chrome.TFrame",height=48);status_slot.pack(side="left",fill="x",expand=True)
        status_slot.pack_propagate(False)
        status_label=ttk.Label(status_slot,textvariable=self.message,style="Status.Chrome.TLabel",
                               padding=(8,2),anchor="w",justify="left")
        status_label.pack(fill="both",expand=True)
        status_slot.bind("<Configure>",lambda e:status_label.configure(wraplength=max(1,e.width-16)))
        self.operation_text=tk.StringVar(value="")
        self.operation_label=ttk.Label(footer,textvariable=self.operation_text,style="Chrome.TLabel",wraplength=180,width=23)
        self.operation_bar=ttk.Progressbar(footer,length=90,mode="indeterminate")
        self.sidebar=ttk.Frame(root,style="Chrome.TFrame",padding=(8,10,8,8))
        self.sidebar.pack(side="left",fill="y")
        ttk.Label(self.sidebar,text="Workspace",style="Workspace.Chrome.TLabel").pack(anchor="w",pady=(0,4))
        self.workspace_status=tk.StringVar(value="Not connected")
        # The requested width must not depend on live text. Otherwise Tk
        # can shrink/grow the sidebar (and the jog buttons beside it) when
        # Holding changes to Moving, especially with Windows font metrics.
        self.workspace_status_label=ttk.Label(self.sidebar,textvariable=self.workspace_status,style="Status.Chrome.TLabel",width=17,wraplength=130,justify="left",anchor="nw")
        self.workspace_status_label.pack(side="bottom",fill="x",anchor="w",pady=8)
        self.workspace_status_label.bind("<Configure>",lambda e:self.workspace_status_label.configure(wraplength=max(1,e.width-16)))
        # Sidebar is the only top-level navigation. Keep the notebook for
        # page ownership, but do not show a second set of navigation tabs.
        tabs = ttk.Notebook(root,style="Workspace.TNotebook"); tabs.pack(side="left",fill="both", expand=True, padx=8, pady=5)
        self.workspace_book=tabs
        # The dashboard must remain reachable on short Windows displays.
        dashboard_page=ttk.Frame(tabs);tabs.add(dashboard_page,text="Dashboard")
        dashboard_scroll=tk.Canvas(dashboard_page,background=theme.BACKGROUND,highlightthickness=0)
        dashboard_bar=ttk.Scrollbar(dashboard_page,orient="vertical",command=dashboard_scroll.yview)
        dashboard_bar.pack(side="right",fill="y");dashboard_scroll.pack(side="left",fill="both",expand=True)
        dashboard_scroll.configure(yscrollcommand=dashboard_bar.set)
        monitor=ttk.Frame(dashboard_scroll,padding=10)
        dashboard_window=dashboard_scroll.create_window((0,0),window=monitor,anchor="nw")
        def dashboard_size(event=None):
            dashboard_scroll.itemconfigure(dashboard_window,width=max(1,dashboard_scroll.winfo_width()))
            dashboard_scroll.configure(scrollregion=dashboard_scroll.bbox("all"))
        monitor.bind("<Configure>",dashboard_size);dashboard_scroll.bind("<Configure>",dashboard_size)
        self.dashboard_scroll=dashboard_scroll
        self.status_text = tk.StringVar(value="No controller data")
        self.device_version=None
        self.mode_family=tk.StringVar(value="FOC")
        self.uart_mode=tk.StringVar(value="Position")
        self.mode_choice=tk.StringVar(value=MODE_LABELS[0])
        self.mode_detail=tk.StringVar(value="")
        self.active_mode=tk.StringVar(value="Mode: disconnected")
        self.control_hint=tk.StringVar(value="")
        self.dashboard_hint=tk.StringVar(value="Connect to load settings.")
        self.motion_unit=tk.StringVar(value=prefs["display_unit"])
        self.relative_distance=tk.StringVar(value="10")
        self.position=tk.StringVar(value="0")
        self.rate=tk.StringVar(value="5")
        self.lease=tk.StringVar(value="250")
        self.torque=tk.StringVar(value="0")
        self.dashboard_rpm=self.rate;self.dashboard_duration=self.lease
        self.step_increment=tk.StringVar(value=prefs["increment"])
        self.jog_press=None;self.jog_timer=None
        self.dashboard_motion=ttk.LabelFrame(monitor,text="Motor control",padding=(12,9))
        self.dashboard_motion.pack(fill="x",pady=(0,10))
        modebar=ttk.Frame(self.dashboard_motion);modebar.pack(fill="x")
        ttk.Label(modebar,text="Mode").pack(side="left")
        self.mode_picker=ttk.Combobox(modebar,textvariable=self.mode_choice,values=MODE_LABELS,state="readonly",width=21)
        self.mode_picker.pack(side="left",padx=4);self.mode_picker.bind("<<ComboboxSelected>>",self.choose_mode)
        self.apply_mode_button=ttk.Button(modebar,text="Switch mode",command=self.apply_operating_mode)
        self.apply_mode_button.pack(side="left")
        self.save_mode_button=ttk.Button(modebar,text="Save mode",command=lambda:self.apply_operating_mode(True))
        self.save_mode_button.pack(side="left",padx=4)
        self.dashboard_enable=ttk.Button(modebar,text="Enable PC control",command=self.enable_pc_control)
        self.dashboard_enable.pack(side="right")
        buttons=ttk.Frame(self.dashboard_motion);buttons.pack(fill="x",pady=(6,4))
        self.dashboard_reverse=ttk.Button(buttons,text="← Reverse",command=lambda:self.dashboard_jog(-1),style="Primary.TButton")
        self.dashboard_reverse.grid(row=0,column=0,sticky="ew",padx=(0,3))
        self.dashboard_forward=ttk.Button(buttons,text="Forward →",command=lambda:self.dashboard_jog(1),style="Primary.TButton")
        self.dashboard_forward.grid(row=0,column=1,sticky="ew",padx=3)
        self.dashboard_stop=ttk.Button(buttons,text="STOP / Disable",command=self.disable,style="Stop.TButton")
        self.dashboard_stop.grid(row=0,column=2,sticky="ew",padx=(3,0))
        for i in range(3):buttons.columnconfigure(i,weight=1,uniform="direction_buttons")
        jogrow=ttk.Frame(self.dashboard_motion);self.increment_row=jogrow;jogrow.pack(fill="x",pady=(0,5))
        ttk.Label(jogrow,text="Increment (full steps)").pack(side="left")
        self.increment_picker=ttk.Combobox(jogrow,textvariable=self.step_increment,values=("Hold","1","5","10","25","50","100","200"),state="readonly",width=7)
        self.increment_picker.pack(side="left",padx=4)
        self.increment_picker.bind("<<ComboboxSelected>>",self.cancel_dashboard_press)
        ttk.Label(jogrow,text="Hold speed (RPM)").pack(side="left",padx=(8,2))
        ttk.Entry(jogrow,textvariable=self.rate,width=7).pack(side="left")
        ttk.Label(jogrow,text="Hold: press and release   Steps: click once").pack(side="left",padx=8)
        for button,direction in ((self.dashboard_reverse,-1),(self.dashboard_forward,1)):
            button.bind("<ButtonPress-1>",lambda event,d=direction:self.start_dashboard_press(event,d))
            button.bind("<ButtonRelease-1>",self.end_dashboard_press)
            button.bind("<Leave>",self.cancel_dashboard_press)
            button.bind("<FocusOut>",self.cancel_dashboard_press)
        inputs=ttk.Frame(self.dashboard_motion);inputs.pack(fill="x")
        self.motion_panels={};self.motion_buttons={}
        for mode in range(6):
            panel=ttk.Frame(inputs);panel.grid(row=0,column=0,sticky="w");panel.grid_remove()
            self.motion_panels[mode]=panel;self.motion_buttons[mode]=[]
        for mode in (0,5):
            ttk.Label(self.motion_panels[mode],text="External STEP/DIR. Enable PC control to temporarily hand over to UART.").pack(side="left")
        pos=self.motion_panels[1]
        ttk.Label(pos,text="Absolute move").pack(side="left")
        # Absolute input and readouts use the shared position unit below.
        ttk.Label(pos,text="Target").pack(side="left",padx=(8,2))
        ttk.Entry(pos,textvariable=self.position,width=8).pack(side="left")
        go=ttk.Button(pos,text="Go to target",command=lambda:self.motion_command(p.MOVE_ABS,self.position))
        go.pack(side="left",padx=3);self.motion_buttons[1].append(go)
        for mode in (2,3):
            panel=self.motion_panels[mode]
            ttk.Label(panel,text="RPM").pack(side="left")
            ttk.Entry(panel,textvariable=self.rate,width=8).pack(side="left",padx=4)
            if mode==3:
                ttk.Label(panel,text="Duration (ms)").pack(side="left")
                ttk.Entry(panel,textvariable=self.lease,width=8).pack(side="left",padx=4)
            else:ttk.Label(panel,text="Continuous until stopped; link loss does not stop it.").pack(side="left")
            # Dashboard direction buttons serve these modes too. The single
            # STOP / Disable remains available regardless of mode.
        panel=self.motion_panels[4]
        ttk.Label(panel,text="Torque (raw)").pack(side="left")
        ttk.Entry(panel,textvariable=self.torque,width=7).pack(side="left",padx=3)
        ttk.Label(panel,text="Duration (ms)").pack(side="left")
        ttk.Entry(panel,textvariable=self.lease,width=7).pack(side="left",padx=3)
        apply=ttk.Button(panel,text="Apply torque",command=lambda:self.numeric_command(p.SET_TORQUE,self.torque,self.lease))
        apply.pack(side="left");self.motion_buttons[4].append(apply)
        refbar=ttk.Frame(self.dashboard_motion);refbar.pack(fill="x",pady=(3,0))
        self.zero_button=ttk.Button(refbar,text="Set local zero",command=self.zero_position)
        self.zero_button.pack(side="left")
        self.dashboard_ack=ttk.Button(refbar,text="Acknowledge fault",command=lambda:self.command(p.ACK))
        self.dashboard_ack.pack(side="left",padx=4)
        ttk.Label(refbar,textvariable=self.active_mode,style="Muted.TLabel").pack(side="right")
        hint_slot=ttk.Frame(self.dashboard_motion,style="Hint.TFrame",height=67);hint_slot.pack(fill="x",pady=(8,0))
        hint_slot.pack_propagate(False)
        hint=ttk.Label(hint_slot,textvariable=self.dashboard_hint,style="Hint.TLabel",padding=(9,7),wraplength=650,anchor="nw",justify="left")
        hint.pack(fill="both",expand=True)
        hint_slot.bind("<Configure>",lambda e:hint.configure(wraplength=max(1,e.width-18)))
        metrics=ttk.Frame(monitor);metrics.pack(fill="x",pady=(0,8))
        tiles=[]
        self.metric_vars=[]
        self.demand_reference=tk.StringVar(value="PID max 8,000 raw")
        for i,label in enumerate(("Actual position","Target position","Following error","Speed","Load")):
            metrics.columnconfigure(i,weight=1,uniform="metric")
            tile=ttk.Frame(metrics,style="Metric.TFrame",padding=(11,9))
            tile.grid(row=0,column=i,sticky="nsew",padx=(0,6 if i<4 else 0))
            tiles.append(tile)
            metric_label=ttk.Label(tile,text=label,style="MetricLabel.TLabel");metric_label.pack(anchor="w")
            if i==4:self.demand_label=metric_label
            var=tk.StringVar(value="—");self.metric_vars.append(var)
            value_style="Position.MetricValue.TLabel" if i==0 else "MetricValue.TLabel"
            value_label=ttk.Label(tile,textvariable=var,style=value_style,anchor="w")
            value_label.pack(fill="x",pady=(2,0))
            if i==4:
                from .tooltips import attach
                reference=ttk.Label(tile,textvariable=self.demand_reference,style="MetricLabel.TLabel",width=15)
                reference.pack(anchor="w")
                helptext="Magnitude of signed drive demand relative to the native PID limit of ±8,000 raw. Negative raw values indicate opposite control effort. This is not PWM duty, current, torque or motor load. Experimental direct torque requests have their own ±1,000 raw command limit; the percentage still uses the PID scale. OPEN mode does not use this PID value."
                for widget in (metric_label,value_label,reference):attach(widget,helptext)
        # Keep telemetry legible at the supported compact window sizes.
        # Reflow depends only on width, never on live text or motor state.
        metric_columns=5
        def layout_metrics(event):
            nonlocal metric_columns
            columns=5 if event.width>=760 else 3
            if columns==metric_columns:return
            metric_columns=columns
            for col in range(len(tiles)):
                metrics.columnconfigure(col,weight=int(col<columns),uniform="metric" if col<columns else "")
            for index,tile in enumerate(tiles):
                row,col=divmod(index,columns)
                span=2 if columns==3 and index==4 else 1
                tile.grid_configure(row=row,column=col,columnspan=span,
                                    padx=(0,6 if col+span<columns else 0),pady=(6 if row else 0,0))
        metrics.bind("<Configure>",layout_metrics)
        # Full native status remains in Diagnostics/report, not repeated here.
        self.action_hint=tk.StringVar(value="Connect to inspect the controller.")
        self.setup_state=tk.StringVar(value="Not connected")
        self.setup_detail=tk.StringVar(value="Connect to read hardware and configuration.")
        self.telemetry_text=tk.StringVar(value="Raw encoder —  |  ADC —  |  Physical EN —")
        self.raw_angle=None
        readiness_card=ttk.Frame(monitor,style="Metric.TFrame",padding=(11,9));readiness_card.pack(fill="x",pady=(2,6))
        self.encoder_dial=tk.Canvas(readiness_card,width=78,height=78,bg=theme.SURFACE,highlightthickness=0);self.encoder_dial.pack(side="left",padx=(0,12))
        info=ttk.Frame(readiness_card,style="Surface.TFrame");info.pack(side="left",fill="both",expand=True)
        ttk.Label(info,textvariable=self.setup_state,style="Readiness.Heading.TLabel",anchor="w").pack(fill="x")
        readiness_detail=ttk.Label(info,textvariable=self.setup_detail,style="MetricLabel.TLabel",wraplength=650)
        readiness_detail.pack(fill="x")
        telemetry=ttk.Label(info,textvariable=self.telemetry_text,style="MetricLabel.TLabel",wraplength=650)
        telemetry.pack(fill="x",pady=(3,0))
        def wrap_readiness(event):
            for label in (readiness_detail,telemetry):
                label.configure(wraplength=max(1,event.width))
        info.bind("<Configure>",wrap_readiness)

        quick=ttk.Frame(monitor);quick.pack(fill="x",pady=4)
        ttk.Button(quick,text="Calibrate motor",command=self.open_calibration,style="Primary.TButton").pack(side="left")
        ttk.Button(quick,text="Diagnostics",command=lambda:self.navigate_workspace("Diagnostics")).pack(side="left",padx=4)
        ttk.Button(quick,text="Motor setup",command=lambda:self.navigate_workspace("Motor setup")).pack(side="left",padx=4)
        self.quick_bar=quick
        self.native_report_button=ttk.Button(quick,text="Copy report",command=lambda:self.copy_diagnostics())
        self.native_save_button=ttk.Button(quick,text="Save report",command=lambda:self.copy_diagnostics(True))
        unit_bar=ttk.Frame(self.dashboard_motion);unit_bar.pack(fill="x",pady=4,before=inputs)
        self.display_unit=self.motion_unit;self.travel_per_rev=tk.StringVar(value=prefs["travel_per_rev"])
        self.unit_bar=unit_bar
        ttk.Label(unit_bar,text="Position units").pack(side="left")
        unit_menu=ttk.Combobox(unit_bar,textvariable=self.display_unit,values=units.UNITS,state="readonly",width=14)
        unit_menu.pack(side="left",padx=4);unit_menu.bind("<<ComboboxSelected>>",lambda _:(self.position.set(""),self.update_units()))
        self.linear_units_frame=ttk.Frame(unit_bar)
        ttk.Label(self.linear_units_frame,text="Travel per motor rev (mm)").pack(side="left",padx=4)
        ttk.Entry(self.linear_units_frame,textvariable=self.travel_per_rev,width=10).pack(side="left")
        self.display_unit.trace_add("write",lambda *_:self.show_linear_units())
        self.show_linear_units()
        self.travel_per_rev.trace_add("write",lambda *_:self.update_units())
        self.unit_text=tk.StringVar(value="Monitor units are independent of motion inputs. CSV uses counts.")

        graph_panel=ttk.LabelFrame(monitor,text="Live telemetry",padding=(11,7))
        graph_panel.pack(fill="both",expand=True,pady=(4,0))
        graph_bar=ttk.Frame(graph_panel);graph_bar.pack(fill="x",pady=(0,4))
        self.graph_view=tk.StringVar(value=prefs["graph_view"] if prefs["graph_view"] in native_graph.VIEWS else "Drive demand")
        self.graph_range=tk.StringVar(value=prefs["graph_range"])
        self.graph_scale=tk.StringVar(value=prefs["graph_scale"])
        self.graph_span=tk.StringVar(value="1")
        self.graph_lower=tk.StringVar(value="-1");self.graph_upper=tk.StringVar(value="1")
        self.graph_scale_context=None
        self.graph_paused=tk.BooleanVar(value=False);self.frozen_history=[]
        for var,options in ((self.graph_view,native_graph.VIEWS),(self.graph_range,preferences.RANGES)):
            picker=ttk.Combobox(graph_bar,textvariable=var,values=options,state="readonly",width=16)
            picker.pack(side="left",padx=3);picker.bind("<<ComboboxSelected>>",lambda _:self.draw_graph())
        self.graph_picker=next(w for w in graph_bar.winfo_children() if isinstance(w,ttk.Combobox))
        ttk.Checkbutton(graph_bar,text="Freeze graph",variable=self.graph_paused,command=self.toggle_graph).pack(side="left",padx=5)
        ttk.Button(graph_bar,text="Clear history",command=self.clear_history).pack(side="left")
        self.graph = tk.Canvas(graph_panel, background=theme.PLOT, highlightbackground=theme.GRID,
                               highlightthickness=1, height=218)
        self.graph.pack(fill="both", expand=True, pady=3)
        self.graph.bind("<Configure>", lambda _: self.draw_graph())
        self.graph.bind("<Map>", lambda _: self.draw_graph())
        self.graph_caption=tk.StringVar(value="Position · counts")
        ttk.Label(graph_panel,textvariable=self.graph_caption,style="Muted.TLabel").pack(anchor="w")
        graph_actions=ttk.Frame(graph_panel);graph_actions.pack(fill="x",pady=4)
        ttk.Button(graph_actions,text="Open live graphs",command=lambda:self.navigate_workspace("Response trace")).pack(side="left")
        ttk.Button(graph_actions,text="Export CSV",command=self.export_csv).pack(side="left",padx=4)
        ttk.Button(graph_actions,text="Motion planner",command=self.open_motion_planner).pack(side="left",padx=4)
        settings = ttk.Frame(tabs, padding=8); tabs.add(settings,text="Motor setup")
        # Single scrollable configuration view; common motor controls first.
        bar=ttk.Frame(settings);bar.pack(fill="x",pady=(0,5))
        ttk.Button(bar,text="Refresh settings",command=self.read_profile).pack(side="left")
        ttk.Button(bar,text="Apply settings",command=lambda:self.apply_configuration(False)).pack(side="left",padx=4)
        ttk.Button(bar,text="Save settings",command=lambda:self.apply_configuration(True),style="Primary.TButton").pack(side="left")
        ttk.Button(bar,text="Calibrate",command=self.open_calibration).pack(side="right")
        self.config_overview=tk.StringVar(value="Settings load on connect. No automatic writes.")
        ttk.Label(settings,textvariable=self.config_overview,wraplength=720).pack(anchor="w",pady=(0,4))
        scroll=ttk.Frame(settings);scroll.pack(fill="both",expand=True)
        canvas=tk.Canvas(scroll,background=theme.BACKGROUND,highlightthickness=0)
        sb=ttk.Scrollbar(scroll,orient="vertical",command=canvas.yview)
        sb.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
        canvas.configure(yscrollcommand=sb.set)
        content=ttk.Frame(canvas);window=canvas.create_window((0,0),window=content,anchor="nw")
        content.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(window,width=e.width))
        self.config_canvas=canvas;self.config_content=content
        # Route the wheel to the closest scrollable canvas under the mouse,
        # including widgets embedded in a canvas window. Leave native
        # text/tree scroll handling intact; comboboxes should not change motor
        # parameters merely because the operator scrolls across them.
        root.bind("<MouseWheel>",self.scroll_workspace,add="+")
        root.bind("<Button-4>",self.scroll_workspace,add="+")
        root.bind("<Button-5>",self.scroll_workspace,add="+")
        current_panel=ttk.LabelFrame(content,text="Motor current (Ma)",padding=(8,5))
        current_panel.pack(fill="x",pady=(0,7))
        self.motor_current_status=tk.StringVar(value="Settings load automatically when connected.")
        self.motor_current_row=ttk.Frame(current_panel);self.motor_current_row.pack(fill="x")
        ttk.Label(self.motor_current_row,text="Nominal mA").pack(side="left")
        # One read/apply/save workflow for all settings, including Ma.
        ttk.Label(current_panel,textvariable=self.motor_current_status,wraplength=690).pack(anchor="w",pady=(4,0))
        ttk.Label(current_panel,text="Ma uses nominal command numbers, not calibrated winding amperage. ADC trip is independent. Save and confirm reference after Drive changes; saved FOC with physical EN may hold automatically. Keep independent stop available.",wraplength=690).pack(anchor="w")
        mode_setup=ttk.Frame(content);mode_setup.pack(fill="x",pady=(0,5))
        ttk.Label(mode_setup,textvariable=self.active_mode).pack(side="left")
        self.arm_button=ttk.Button(mode_setup,text="Enable selected mode",command=self.arm,style="Primary.TButton")
        self.arm_button.pack(side="left",padx=8)
        ttk.Button(mode_setup,text="Dashboard",command=lambda:self.navigate_workspace("Dashboard")).pack(side="right")
        self.config_sections={};self.config_display={}
        group_titles={"Drive":"Motor and driver","Motion":"Motion limits (UART profiles)","Protection":"Protection and fault detection","PID":"Position-loop gains","Travel":"Travel limits"}
        for name, get, put, labels in GROUPS:
            panel=ttk.LabelFrame(content,text=group_titles[name],padding=8)
            self.config_sections[name]=panel
            if name=="Drive":
                # Keep the wire-format variables, but present meaningful motor labels.
                variables=[]
                for i,label in enumerate(labels):
                    row=(0,8,4,7,5,1,2,6,3)[i]
                    if i in (5,6,8):
                        var=tk.StringVar(value="");variables.append(var)
                        choices={5:("1.8° (200 steps/rev)","0.9° (400 steps/rev)"),6:("Normal","Reversed"),8:("L - Active low","H - Active high","Hold - ignore EN")}[i]
                        codes={5:("25","50"),6:("0","1"),8:("0","1","2")}[i]
                        ttk.Label(panel,text={5:"Motor step angle",6:"Direction",8:"Enable input mode"}[i]).grid(row=row,column=0,sticky="w",padx=4,pady=3)
                        display=tk.StringVar()
                        menu=ttk.Combobox(panel,textvariable=display,values=choices,state="readonly",width=22)
                        menu.grid(row=row,column=1,sticky="w",padx=5)
                        def reflect(*_, v=var, d=display, c=codes, labels=choices):
                            d.set(labels[c.index(v.get())] if v.get() in c else "")
                        var.trace_add("write",reflect)
                        menu.bind("<<ComboboxSelected>>",lambda _,v=var,d=display,c=codes,labels=choices:v.set(c[labels.index(d.get())]))
                    elif i==0:
                        var=tk.StringVar(value="");variables.append(var)
                        ttk.Label(panel,text="Microsteps / full step").grid(row=row,column=0,sticky="w",padx=4,pady=3)
                        ttk.Combobox(panel,textvariable=var,values=("1","2","4","8","16","32","64","128","256"),width=18).grid(row=row,column=1,sticky="w",padx=5)
                    elif i==2:
                        variables.append(tk.StringVar(value="")) # Ma editor above is the single current entry.
                    else:
                        variables.append(self.config_field(panel,name,i,row,"Overcurrent trip (raw ADC)" if i==7 else label))
                self.drive_summary_text=tk.StringVar(value="Read Drive settings to calculate pulses/rev.")
                ttk.Label(panel,textvariable=self.drive_summary_text,wraplength=620).grid(row=len(labels)+1,column=0,columnspan=3,sticky="w",pady=5)
                for var in (variables[0],variables[5],self.travel_per_rev):
                    var.trace_add("write",lambda *_:self.update_drive_summary())
            else:
                variables = [self.config_field(panel,name,i,i,label) for i,label in enumerate(labels)]
            self.config_vars.append(variables)
            # All editable settings share the workspace Apply/Save buttons.
            note=tk.StringVar(value="Controller settings not read yet");self.settings_notes[name]=note
            ttk.Label(panel,textvariable=note,foreground="#92c6f4",wraplength=650).grid(row=len(labels)+2,column=0,columnspan=3,sticky="w",pady=(2,5))
            # Existing settings rows show the last readback, with previous
            # value and an asterisk when the draft is different.
            inline=[]
            for i in range(len(labels)):
                value=tk.StringVar(value="—");inline.append(value)
                if name!="Drive" or i!=2:ttk.Label(panel,textvariable=value,foreground="#aeb9c8").grid(row=(0,8,4,7,5,1,2,6,3)[i] if name=="Drive" else i,column=2,sticky="w",padx=5)
            self.settings_inline[name]=inline
            for var in variables:var.trace_add("write",lambda *_,n=name:self.refresh_settings_note(n))
        self.motor_current=self.config_vars[3][2]
        self.motor_current_picker=ttk.Combobox(self.motor_current_row,textvariable=self.motor_current,width=10,values=(),state="disabled")
        self.motor_current_picker.pack(side="left",padx=5)
        ttk.Label(self.motor_current_row,text="Use Apply settings or Save settings above.").pack(side="left",padx=4)
        self.refresh_motor_current()
        for name in ("Drive","Motion","Protection","Travel"):
            self.config_sections[name].pack(fill="x",pady=(0,6))
        ttk.Button(content,text="Edit position-loop gains in PID tuning",command=lambda:self.navigate_workspace("PID tuning")).pack(anchor="w",pady=(0,6))
        ttk.Label(content,text="Settings affect real hardware. Readbacks show applied RAM; flash save is separate. Setup inhibits output; explicit Arm releases inhibit. PID and motion previews are available in the existing Tuning and Motion views.",wraplength=700).pack(anchor="w",pady=4)
        ttk.Label(content,text="Factory settings not yet implemented: UART baud/address, STEP/DIR interpolation, automatic origin return, display sleep, separate hold current. Actual current in amperes not calibrated.",wraplength=700).pack(anchor="w",pady=4)

        profile_bar=ttk.Frame(content);profile_bar.pack(fill="x",pady=4)
        ttk.Button(profile_bar,text="Export controller profile",command=self.export_profile).pack(side="left",padx=4)
        ttk.Button(profile_bar,text="Load profile into editors",command=self.import_profile).pack(side="left")

        tuning_page=ttk.Frame(tabs,padding=8);tabs.add(tuning_page,text="Tuning")
        tune_tabs=ttk.Notebook(tuning_page);tune_tabs.pack(fill="both",expand=True)
        advanced=ttk.Frame(tabs,padding=8);tabs.add(advanced,text="Advanced")
        advanced_tabs=ttk.Notebook(advanced);advanced_tabs.pack(fill="both",expand=True)
        pid_panel=ttk.Frame(tune_tabs,padding=10);tune_tabs.add(pid_panel,text="PID editor")
        self.pid_preview_vars=self.config_vars[1]
        ttk.Label(pid_panel,text="PID gain editor",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(pid_panel,text="Drag or type a value. Nothing is sent until Apply. Gains use Q12: 4096 = 1.0.",wraplength=750).pack(anchor="w",pady=3)
        gains=ttk.Frame(pid_panel);gains.pack(fill="x")
        self.pid_scales=[]
        for i,(label,helptext) in enumerate((("Kp","Correction from position error"),("Ki","Accumulated error per 1 ms tick"),("Kd","Damping from measured motion"),("Deadband","Ignore small stationary errors"),("Output limit","Maximum controller demand"))):
            var=self.pid_preview_vars[i]
            ttk.Label(gains,text=label,width=13).grid(row=i,column=0,sticky="w")
            scale=ttk.Scale(gains,from_=0 if i!=4 else 1,to=(16384,1024,16384,256,2047)[i],command=lambda value,v=var:v.set(str(round(float(value)))))
            scale.grid(row=i,column=1,sticky="ew",padx=6)
            self.pid_scales.append(scale)
            ttk.Entry(gains,textvariable=var,width=10).grid(row=i,column=2,padx=4)
            ttk.Label(gains,text=helptext).grid(row=i,column=3,sticky="w")
            var.trace_add("write",lambda *_:self.refresh_pid_preview())
        gains.columnconfigure(1,weight=1)
        pidbar=ttk.Frame(pid_panel);pidbar.pack(fill="x",pady=5)
        ttk.Button(pidbar,text="Read gains",command=lambda:self.read_settings_group("PID")).pack(side="left")
        ttk.Button(pidbar,text="Apply to RAM",command=lambda:self.numeric_command(p.SET_PID,*self.pid_preview_vars),style="Primary.TButton").pack(side="left",padx=4)
        ttk.Button(pidbar,text="Save configuration",command=self.save).pack(side="left")
        self.pid_compare=tk.BooleanVar(value=True)
        ttk.Checkbutton(pidbar,text="Compare readback",variable=self.pid_compare,command=self.refresh_pid_preview).pack(side="right")
        self.pid_preview=tk.Canvas(pid_panel,height=180,background=theme.PLOT,highlightthickness=0)
        self.pid_preview.pack(fill="both",expand=True,pady=4)
        self.pid_preview.bind("<Configure>",lambda _:self.refresh_pid_preview())
        self.pid_preview_note=tk.StringVar(value="Read gains to begin.")
        ttk.Label(pid_panel,textvariable=self.pid_preview_note,wraplength=780).pack(anchor="w")
        phases=ttk.Frame(tune_tabs,padding=10);tune_tabs.add(phases,text="Phases")
        self.phase_page=(tabs,tuning_page,tune_tabs,phases)
        self.phase_history=deque(maxlen=120);self.phase_last=None;self.phase_sample=None
        ttk.Label(phases,text="Two-phase winding feedback",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(phases,text="Measured signed ADC counts, not amperes. Serial snapshots are not PWM-rate waveforms.",wraplength=780).pack(anchor="w",pady=4)
        self.phase_note=tk.StringVar(value="Connect to read live feedback.")
        ttk.Label(phases,textvariable=self.phase_note,wraplength=780).pack(anchor="w")
        self.phase_canvas=tk.Canvas(phases,height=250,background=theme.PLOT,highlightthickness=0)
        self.phase_canvas.pack(fill="both",expand=True,pady=5)
        self.phase_canvas.bind("<Configure>",lambda _:self.draw_phases())
        ttk.Button(phases,text="Read now",command=self.read_phases).pack(anchor="w")
        self.phase_canvas.bind("<Map>",lambda _:self.draw_phases())
        teach = ttk.Frame(advanced_tabs, padding=12); advanced_tabs.add(teach, text="Teach travel")
        ttk.Label(teach, text="Disable motor output and external EN. Establish a known reference, then move the mechanism by hand to each endpoint. Apply limits before saving. Saving invalidates the position reference.", wraplength=850).grid(row=0, column=0, columnspan=3, sticky="w", pady=8)
        self.reference = self.field(teach, 1, "Known reference (counts)", "0")
        ttk.Button(teach, text="Confirm reference", command=lambda: self.numeric_command(p.CONFIRM_REFERENCE, self.reference)).grid(row=1, column=2)
        ttk.Button(teach, text="Begin teaching", command=self.begin_teach).grid(row=2,column=0,sticky="w",pady=8)
        self.captured = [tk.StringVar(value="Not captured"), tk.StringVar(value="Not captured")]
        for i, name in enumerate(("Minimum", "Maximum")):
            ttk.Button(teach, text="Capture " + name, command=lambda i=i: self.submit(lambda c: c.capture_limit(i==1), lambda data: self.captured[i].set(str(data)))).grid(row=3+i,column=0,sticky="w",pady=4)
            ttk.Label(teach, textvariable=self.captured[i]).grid(row=3+i,column=1,sticky="w")
        self.lower = self.field(teach, 5, "Lower inward margin (counts)", "0")
        self.upper = self.field(teach, 6, "Upper inward margin (counts)", "0")
        ttk.Button(teach, text="Apply taught limits", command=lambda: self.numeric_command(p.TEACH_APPLY,self.lower,self.upper)).grid(row=7,column=0,sticky="w",pady=8)
        ttk.Button(teach, text="Cancel teaching", command=self.cancel_teach).grid(row=7,column=1)
        ttk.Label(teach, textvariable=self.status_text, justify="left", wraplength=850).grid(row=8,column=0,columnspan=3,sticky="w",pady=12)
        diagnostics = ttk.Frame(advanced_tabs, padding=12); advanced_tabs.add(diagnostics, text="Diagnostics")
        self.diagnostics_page=(tabs,advanced,advanced_tabs,diagnostics)
        self.calibration_text = tk.StringVar(value="Calibration not inspected")
        ttk.Button(diagnostics, text="Inspect calibration", command=self.inspect_calibration).pack(anchor="w")
        ttk.Label(diagnostics, textvariable=self.calibration_text, justify="left", wraplength=850).pack(anchor="w", pady=10)
        self.detail_text=tk.StringVar(value="No diagnostic snapshot")
        self.diagnostic_notice=tk.StringVar(value="If readings differ from expected behavior, review the test guide and report reproducible problems.")
        ttk.Label(diagnostics,textvariable=self.diagnostic_notice,wraplength=700,justify="left").pack(anchor="w",pady=4)
        ttk.Button(diagnostics,text="Read hardware and timing snapshot",command=self.read_diagnostics).pack(anchor="w")
        report_actions=ttk.Frame(diagnostics);report_actions.pack(anchor="w",pady=4)
        ttk.Button(report_actions,text="Copy full report",command=self.copy_diagnostics).pack(side="left")
        ttk.Button(report_actions,text="Copy active errors",command=self.copy_connection_error).pack(side="left",padx=4)
        ttk.Button(report_actions,text="Save report (.txt)",command=lambda:self.copy_diagnostics(save=True)).pack(side="left",padx=6)
        ttk.Button(report_actions,text="Testing & issue guide",command=self.open_diagnostic_guide).pack(side="left")
        self.bench_tools=ttk.Frame(diagnostics)
        self.bench_capture_button=ttk.Button(self.bench_tools,text="Capture 5 s bench CSV",command=self.capture_bench_csv)
        self.bench_capture_button.pack(anchor="w",pady=4)
        ttk.Label(self.bench_tools,text="Copy full report includes frozen ADC history and register configuration on BRINGUP 0.1.31+. Copy before power cycling; no scope required.",wraplength=700).pack(anchor="w")
        self.diagnostic_details=ttk.Frame(diagnostics)
        self.diagnostic_details.pack(fill="x",pady=3)
        detail=tk.Text(self.diagnostic_details,height=4,wrap="word",background=theme.PLOT,foreground="#d8e2f0",state="disabled")
        detail_scroll=ttk.Scrollbar(self.diagnostic_details,command=detail.yview)
        detail.configure(yscrollcommand=detail_scroll.set);detail_scroll.pack(side="right",fill="y");detail.pack(side="left",fill="x",expand=True)
        def refresh_detail(*_):
            detail.configure(state="normal");detail.delete("1.0","end");detail.insert("1.0",self.detail_text.get());detail.configure(state="disabled")
        self.detail_text.trace_add("write",refresh_detail);refresh_detail()
        terminal=ttk.LabelFrame(diagnostics,text="Serial command console / traffic log",padding=3)
        terminal.pack(fill="both",expand=True,pady=(3,0))
        self.console_panel=ConsolePanel(terminal,self);self.console_panel.pack(fill="both",expand=True)
        tuning = ttk.Frame(tune_tabs, padding=12); tune_tabs.add(tuning, text="Response trace")
        self.trace_count = self.field(tuning, 0, "Samples (1–160)", "160")
        self.trace_interval = self.field(tuning, 1, "Sample interval (ms)", "5")
        self.trace_tolerance = self.field(tuning, 2, "Settling tolerance (counts)", "16")
        self.trace_text = tk.StringVar(value="Start recording, command one position move, then disable output before retrieving the trace.")
        self.trace_rows = []
        ttk.Button(tuning,text="Start trace",command=lambda: self.numeric_command(p.TRACE_START,self.trace_count,self.trace_interval)).grid(row=3,column=0,sticky="w")
        ttk.Button(tuning,text="Stop trace",command=lambda: self.command(p.TRACE_STOP)).grid(row=3,column=1,sticky="w")
        ttk.Button(tuning,text="Trace status",command=lambda: self.submit(lambda c:c.read(p.TRACE_STATUS),self.show_trace_status)).grid(row=4,column=0,sticky="w")
        ttk.Button(tuning,text="Retrieve and analyze",command=self.get_trace).grid(row=4,column=1,sticky="w")
        ttk.Button(tuning,text="Export trace CSV",command=self.export_trace).grid(row=5,column=0,sticky="w")
        ttk.Label(tuning,textvariable=self.trace_text,justify="left",wraplength=850).grid(row=6,column=0,columnspan=3,sticky="w",pady=12)
        trials = ttk.Frame(tune_tabs, padding=12); tune_tabs.add(trials, text="PID trials")
        self.trials = []; self.trial_pending = None; self.trial_monitor=False
        self.trial_end = self.field(trials, 0, "Test endpoint (absolute counts)", "")
        self.trial_count = self.field(trials, 1, "Samples (1–160)", "160")
        self.trial_interval = self.field(trials, 2, "Sample interval (ms)", "10")
        self.trial_tolerance = self.field(trials, 3, "Settling tolerance (counts)", "16")
        self.trial_tail = self.field(trials, 4, "Post-move observation (ms)", "200")
        self.trial_profile = tk.StringVar(value="Balanced")
        ttk.Label(trials,text="Ranking objective").grid(row=5,column=0,sticky="w")
        profiles=ttk.Combobox(trials,textvariable=self.trial_profile,values=PROFILES,state="readonly",width=18)
        profiles.grid(row=5,column=1,sticky="w"); profiles.bind("<<ComboboxSelected>>",lambda _:self.show_trials())
        ttk.Button(trials,text="Record one test move",command=self.start_trial).grid(row=6,column=0,sticky="w",pady=5)
        ttk.Button(trials,text="Retrieve completed trial",command=self.retrieve_trial).grid(row=6,column=1,sticky="w")
        ttk.Button(trials,text="Copy best gains to PID editor",command=self.copy_best_gains).grid(row=7,column=0,sticky="w")
        ttk.Button(trials,text="Clear trial comparisons",command=self.clear_trials).grid(row=7,column=1,sticky="w")
        self.auto_retrieve=tk.BooleanVar(value=True)
        ttk.Checkbutton(trials,text="Watch recording and retrieve after manual disable",variable=self.auto_retrieve).grid(row=8,column=0,columnspan=3,sticky="w")
        self.trial_text = tk.StringVar(value="Arm position mode at a known starting point with travel limits and protect policy enabled. Record one test move, wait for the trace to finish, disable output, then retrieve. Return to the same start and repeat with other gains. Low effort is not a noise measurement.")
        ttk.Label(trials,textvariable=self.trial_text,justify="left",wraplength=850).grid(row=9,column=0,columnspan=3,sticky="w",pady=12)
        search = ttk.Frame(tune_tabs, padding=12); tune_tabs.add(search,text="Gain search")
        self.search_caps = self.field(search,0,"Upper Kp, Ki, Kd (Q12)","")
        self.search_step = self.field(search,1,"Initial step (% of upper bounds)","10")
        self.search_repeats = self.field(search,6,"Required runs per gain set (1–10)","2")
        self.search_candidate = None; self.search_rejected = set()
        self.search_text = tk.StringVar(value="Record a baseline in PID trials, then enter reviewed per-gain upper bounds separated by commas. Zero locks that gain at zero. The selected ranking objective is shared with PID trials.")
        ttk.Button(search,text="Suggest next gains to PID editor",command=self.next_gains).grid(row=2,column=0,sticky="w",pady=6)
        ttk.Button(search,text="Skip last candidate",command=self.skip_gains).grid(row=2,column=1,sticky="w")
        ttk.Button(search,text="Copy best measured gains",command=self.copy_best_gains).grid(row=3,column=0,sticky="w")
        ttk.Button(search,text="Reset skipped candidates",command=self.reset_search).grid(row=3,column=1,sticky="w")
        ttk.Button(search,text="Apply suggested gains to RAM",command=self.apply_suggested).grid(row=4,column=0,sticky="w",pady=5)
        ttk.Label(search,textvariable=self.search_text,justify="left",wraplength=850).grid(row=5,column=0,columnspan=3,sticky="w",pady=12)
        calibrate = ttk.Frame(advanced_tabs, padding=10); advanced_tabs.add(calibrate,text="Calibration")
        self.cal_active=False; self.cal_need_step=False; self.cal_sweep=None;self.cal_sweep_drive=None
        self.lut_active=False; self.lut_transfer=None
        self.calibration_page=(tabs,advanced,advanced_tabs,calibrate)
        ttk.Label(calibrate,text="Motor commissioning",style="Heading.TLabel").pack(anchor="w")
        self.cal_ready_text=tk.StringVar(value="Connect to inspect calibration readiness.")
        self.cal_ready_summary=tk.StringVar(value="Readiness unknown")
        self.cal_ready_limit=None
        self.cal_checks=None
        controls=ttk.Frame(calibrate);controls.pack(fill="x",pady=(5,2))
        ttk.Label(controls,text="1. Prepare",style="Heading.TLabel").pack(side="left")
        ttk.Button(controls,text="Refresh checks",command=self.check_calibration).pack(side="right")

        ttk.Button(controls,text="Drive settings",command=lambda:(tabs.select(settings),self.config_canvas.yview_moveto(0))).pack(side="right",padx=4)
        ttk.Label(calibrate,text="Start checks readiness automatically. After a successful sweep, Save & program writes the table and settings. Original same-board backup recovery is below.",wraplength=640).pack(anchor="w",pady=3)
        ttk.Label(calibrate,textvariable=self.cal_ready_summary,wraplength=780).pack(anchor="w")
        readiness=ttk.Frame(calibrate);readiness.pack(fill="both",expand=True,pady=3)
        self.cal_tree=ttk.Treeview(readiness,columns=("check","result","action"),show="headings",height=4)
        for key,title,width in (("check","Requirement",160),("result","Result",80),("action","What to do",420)):
            self.cal_tree.heading(key,text=title);self.cal_tree.column(key,width=width,minwidth=60,stretch=key=="action")
        scroll=ttk.Scrollbar(readiness,orient="vertical",command=self.cal_tree.yview)
        self.cal_tree.configure(yscrollcommand=scroll.set)
        self.cal_tree.tag_configure("ok",foreground="#86d7a3")
        self.cal_tree.tag_configure("blocked",foreground="#f2a09a")
        self.cal_tree.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        current=ttk.Frame(calibrate);current.pack(fill="x",pady=(4,0))
        ttk.Label(current,text="2. Sweep",style="Heading.TLabel").grid(row=0,column=0,sticky="w")
        self.cal_current=tk.StringVar(value="100")
        self.cal_hysteresis=tk.StringVar(value="16")
        ttk.Label(current,text="Calibration current command").grid(row=1,column=0,sticky="w")
        ttk.Entry(current,textvariable=self.cal_current,width=9).grid(row=1,column=1,padx=4,sticky="w")
        ttk.Button(current,text="Use motor current",command=self.use_motor_current_for_calibration).grid(row=0,column=2,columnspan=2,sticky="e")
        ttk.Label(current,text="Agreement tolerance").grid(row=1,column=2,sticky="w")
        ttk.Entry(current,textvariable=self.cal_hysteresis,width=7).grid(row=1,column=3,padx=4,sticky="w")
        self.cal_current_note=tk.StringVar(value="Counts are not amps. Current limit unknown until connected.")
        ttk.Label(current,textvariable=self.cal_current_note,wraplength=720).grid(row=2,column=0,columnspan=4,sticky="w")
        self.cal_current.trace_add("write",lambda *_:self.update_cal_current())
        sweepbar=ttk.Frame(calibrate);sweepbar.pack(fill="x",pady=3)
        self.cal_start_button=ttk.Button(sweepbar,text="Start calibration",command=self.start_calibration,style="Primary.TButton",state="disabled")
        self.cal_start_button.pack(side="left")
        ttk.Button(sweepbar,text="Stop",command=self.stop_calibration,style="Stop.TButton").pack(side="left",padx=4)
        self.sweep_progress=ttk.Progressbar(sweepbar,maximum=400,length=150)
        self.sweep_progress.pack(side="left",fill="x",expand=True,padx=5)
        self.sweep_canvas=tk.Canvas(calibrate,height=120,background=theme.PLOT,highlightthickness=0)
        self.sweep_canvas.pack(fill="x",pady=(2,3))
        self.sweep_graph_note=tk.StringVar(value="Forward / reverse encoder sweep")
        ttk.Label(calibrate,textvariable=self.sweep_graph_note,wraplength=740).pack(anchor="w")
        self.sweep_canvas.bind("<Configure>",lambda _:self.draw_sweep_graph())
        self.cal_text=tk.StringVar(value="Uncouple and secure the motor. Use a current-limited supply and independent hardware stop.")
        ttk.Label(calibrate,textvariable=self.cal_text,justify="left",wraplength=780).pack(anchor="w",pady=3)
        program=ttk.Frame(calibrate);program.pack(fill="x",pady=(4,0))
        ttk.Label(program,text="3. Store calibration",style="Heading.TLabel").pack(side="left")
        ttk.Button(program,text="Open diagnostics",command=lambda:self.navigate_workspace("Diagnostics")).pack(side="right")
        programbar=ttk.Frame(calibrate);programbar.pack(fill="x",pady=3)
        self.cal_program_button=ttk.Button(programbar,text="Save & program calibration",command=self.start_lut,style="Primary.TButton",state="disabled")
        self.cal_program_button.pack(side="left")
        ttk.Button(programbar,text="Export table",command=self.export_calibration).pack(side="left",padx=4)
        ttk.Button(programbar,text="Import factory backup",command=self.import_factory_calibration).pack(side="left",padx=4)
        ttk.Button(programbar,text="Abort write",command=self.abort_lut).pack(side="left")
        self.lut_progress=ttk.Progressbar(programbar,maximum=32768,length=150)
        self.lut_progress.pack(side="left",fill="x",expand=True,padx=5)
        # Direct navigation retains the original tab groups for familiar access.
        self.workspace_routes={
            "Dashboard":(tabs,dashboard_page,None,None),
            "Motor setup":(tabs,settings,None,None),
            "PID tuning":(tabs,tuning_page,tune_tabs,pid_panel),
            "Response trace":(tabs,tuning_page,tune_tabs,tuning),
            "Calibration":self.calibration_page,
            "Travel limits":(tabs,advanced,advanced_tabs,teach),
            "Phase feedback":self.phase_page,
            "Diagnostics":self.diagnostics_page,
        }
        self.workspace_buttons={}
        for name in self.workspace_routes:
            button=ttk.Button(self.sidebar,text="Live graphs" if name=="Response trace" else name,width=15,
                              style="Nav.TButton",command=lambda n=name:self.navigate_workspace(n))
            button.pack(fill="x",pady=2);self.workspace_buttons[name]=button
        self.workspace_buttons["Travel limits"].pack_forget()
        self.workspace_buttons["Phase feedback"].pack_forget()
        self.workspace_books=(tabs,advanced_tabs)
        # Show direct destinations instead of duplicate nested navigation.
        advanced_tabs.configure(style="Workspace.TNotebook")
        for book in (tabs,advanced_tabs,tune_tabs):
            book.bind("<<NotebookTabChanged>>",self.highlight_workspace,add="+")
        self.highlight_workspace()

        self.refresh_workspace()
        self.native_disconnected_ui()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.pump_timer=root.after(50,self.pump)
        root.bind("<Destroy>",self.cancel_pump,add="+")
        self.next_poll = 0
        self.refresh_ports()

    def open_motion_planner(self):
        if self.native is None:self.message.set("Connect the controller to open its UART motion planner.");return
        self.native.pages.show_planner()
    def highlight_workspace(self,_event=None):
        selected=self.workspace_book.select()
        native_pages=getattr(self.native,"pages",None)
        active=next((name for name,page in native_pages.frames.items() if str(page)==selected),None) if native_pages else None
        if active is None:
            for name,(_,page,subbook,subpage) in self.workspace_routes.items():
                if str(page)==selected and (subbook is None or subbook.select()==str(subpage)):
                    active=name
                    break
        for name,button in self.workspace_buttons.items():
            button.state(["selected" if name==active else "!selected"])

    def native_disconnected_ui(self):
        if self.native is not None or self.connected:return
        self.workspace_book.select(self.workspace_routes["Dashboard"][1])
        self.mode_picker.configure(values=("OPEN","FOC","UART"),state="disabled")
        self.mode_choice.set("FOC")
        self.save_mode_button.pack_forget()
        self.apply_mode_button.configure(text="Apply mode",state="disabled")
        self.dashboard_enable.configure(text="Enable",style="Enable.TButton",state="disabled")
        self.dashboard_stop.configure(text="Stop motion",state="disabled")
        self.dashboard_ack.configure(state="disabled")
        self.increment_row.pack_forget()
        for panel in self.motion_panels.values():panel.grid_remove()
        self.active_mode.set("No controller connected")
        self.dashboard_hint.set("Select the COM port, baud and address above, then Connect controller. Connecting does not change motor settings.")
        self.demand_label.configure(text="Drive demand")
        self.demand_reference.set("PID max 8,000 raw")
        self.graph_picker.configure(values=native_graph.VIEWS)
        self.port_picker.configure(state="normal");self.baud_picker.configure(state="readonly");self.address_picker.configure(state="readonly")
        if self.controller_windows is not None:self.shared_uart_picker.configure(state="normal")
        self.disconnect_button.configure(state="disabled");self.connect_button.configure(text="Connect controller",state="normal")
        self.draw_graph()
    def navigate_workspace(self,name):
        if self.native is not None:
            self.native.pages.navigate(name);return
        if not self.connected and name not in ("Dashboard","Diagnostics"):
            self.message.set("Connect the controller to open "+("Live graphs" if name=="Response trace" else name)+".");return
        self.cancel_dashboard_press()
        if self.recovery=="Diagnostic firmware" and name!="Diagnostics":return
        book,page,subbook,subpage=self.workspace_routes[name]
        book.select(page)
        if subbook is not None:subbook.select(subpage)

    def refresh_workspace(self):
        if self.native is not None:self.native.controls();return
        if not hasattr(self,"workspace_routes"):return
        diag=self.recovery=="Diagnostic firmware"
        if diag:
            if not self.bench_tools.winfo_manager():
                self.bench_tools.pack(anchor="w",before=self.diagnostic_details)
            self.bench_capture_button.configure(state="normal" if self.connected and not self.link_uncertain else "disabled")
        else:self.bench_tools.pack_forget()
        main,advanced,sub,detail=self.diagnostics_page
        if diag:
            main.select(advanced);sub.select(detail)
        for book,allowed in ((main,advanced),(sub,detail)):
            for tab in book.tabs():
                book.tab(tab,state="disabled" if diag and tab!=str(allowed) else "normal")
        for name,button in self.workspace_buttons.items():
            button.configure(state="disabled" if diag and name!="Diagnostics" else "normal")
        if self.link_uncertain:self.workspace_status.set("LINK LOST\nMotor state unknown")
        elif diag:self.workspace_status.set("BRINGUP\nOutput inhibited")
        elif self.recovery:self.workspace_status.set("Recovery only")
        elif self.snapshot:
            status,run=self.snapshot
            self.workspace_status.set("FAULT / CHECK OUTPUT" if status["faults"] or run["pending_fault"] else "Motor energized" if run["flags"]&1 else "Output disabled")
        else:self.workspace_status.set("Waiting for data" if self.connected else "Not connected")
        self.refresh_cal_start()
        self.refresh_motor_current()
        self.refresh_mode_controls()

    def config_field(self,parent,name,index,row,label):
        key=(name,index)
        choices={("Protection",6):("Monitor","Warn","Protect"),("Motion",4):("Trapezoid","S-curve"),("Travel",2):("Disabled","Enabled")}
        if key not in config_units.FIELDS and key not in choices:return self.field(parent,row,label,"")
        raw=tk.StringVar(value="");shown=tk.StringVar(value="");busy=[False]
        title=config_units.FIELDS[key][0] if key in config_units.FIELDS else {"Protection":"Protection policy","Motion":"Motion profile","Travel":"Travel limits"}[name]
        ttk.Label(parent,text=title).grid(row=row,column=0,sticky="w",padx=4,pady=3)
        if key in choices:
            widget=ttk.Combobox(parent,textvariable=shown,values=choices[key],state="readonly",width=18)
        else:widget=ttk.Entry(parent,textvariable=shown,width=18)
        widget.grid(row=row,column=1,sticky="w",padx=5)
        self.config_display[key]=shown
        def reflect(*_):
            if busy[0]:return
            busy[0]=True
            try:
                value=raw.get()
                shown.set(config_units.display(key,value) if key in config_units.FIELDS else choices[key][int(value)] if value else "")
            except (ValueError,IndexError):shown.set("")
            finally:busy[0]=False
        def edit(*_):
            if busy[0]:return
            busy[0]=True
            try:
                value=shown.get()
                raw.set(str(config_units.native(key,value) if key in config_units.FIELDS else choices[key].index(value)) if value else "")
            except ValueError:raw.set("")
            finally:busy[0]=False
        raw.trace_add("write",reflect);shown.trace_add("write",edit)
        return raw

    @staticmethod
    def field(parent, row, label, initial):
        ttk.Label(parent, text=label).grid(row=row,column=0,sticky="w",padx=4,pady=3)
        var = tk.StringVar(value=initial)
        ttk.Entry(parent, textvariable=var, width=18).grid(row=row,column=1,sticky="w",padx=5)
        return var

    @staticmethod
    def fill(variables, values):
        for var, val in zip(variables, values):
            var.set(str(val))

    def submit(self, action, done=None, quiet=False, urgent=False, internal=False):
        if getattr(self,"native",None) is not None:
            if not quiet:self.message.set("This operation has not yet been migrated to native controller. No command sent.")
            return False
        if urgent:
            self.cancel_trial.set()
            self.cancel_calibration.set()
        elif (self.link_uncertain or self.recovery or self.closing or self.cal_active or self.lut_active or self.reopen_pending or self.disconnect_pending) and not internal:
            if not quiet: self.message.set("Connection needs recovery or calibration owns it. Stop, finish or reconnect first.")
            return False
        if not self.connected:
            if not quiet: self.message.set("Connect first.")
            return False
        if self.future is not None:
            if not quiet and (urgent or (self.quiet and self.pending is None)):
                self.pending = (action, done, urgent, internal)
                self.message.set("Command queued after current transaction.")
                return True
            if not quiet:
                self.message.set("Serial transaction in progress. Hardware stop remains independent.")
            return False
        def run_action():
            client=self.client
            if client is None:return action(client)
            old=getattr(client,"traffic_source","system")
            client.traffic_source="workflow" if internal and quiet else "poll" if quiet else "studio"
            try:return action(client)
            finally:client.traffic_source=old
        self.future = self.worker.submit(run_action)
        self.done, self.quiet = done, quiet
        return True

    def disable(self):
        if self.native is not None:self.native.disable();return
        if self.factory_window is not None:
            self.factory_window.factory_disable();return
        self.cancel_dashboard_press()
        self.cancel_calibration.set()
        self.cal_active=False;self.cal_need_step=False;self.lut_active=False
        self.reset_readiness("Disable requested — check controller status.")
        def stop(c):
            c.write(p.DISABLE)
            return c.status(),c.run_status()
        self.submit(stop,self.update_monitor,urgent=True)

    def set_enable_hold(self,hold):
        if not self.connected or self.link_uncertain or self.recovery or self.cal_active or self.lut_active:
            self.message.set("Stop any active operation and connect to motor firmware first.");return
        def change(c):
            r=c.run_status()
            if not r["flags"]&p.RUN_HOLD_SUPPORTED:raise ValueError("Update MOTOR firmware for software EN hold.")
            if r["flags"]&1 or r["flags"]&16:raise ValueError("Disable output and finish teaching before changing EN hold.")
            c.write(p.SET_ENABLE_HOLD,int(hold))
            return c.status(),c.run_status()
        def done(monitor):
            self.update_monitor(monitor);self.reset_readiness("EN hold changed — refresh checks.")
            self.message.set("EN held inactive. Save settings, program calibration or confirm reference." if hold else "Setup inhibit released. Selected EN mode controls permission; no motion started.")
        self.submit(change,done)

    def reset_captures(self, _):
        for var in self.captured: var.set("Not captured")

    def begin_teach(self):
        self.submit(lambda c: c.write(p.TEACH_BEGIN), self.reset_captures)

    def cancel_teach(self):
        self.submit(lambda c: c.write(p.TEACH_CANCEL), self.reset_captures)

    def refresh_ports(self):
        try:
            from serial.tools import list_ports
            ports = tuple(sorted(port.device for port in list_ports.comports()))
            self.port_picker["values"] = ports
            # Never select a port automatically. The operator chooses the device.
        except Exception as exc:
            self.message.set("Port enumeration failed: "+str(exc)+". Enter the port manually.")

    def update_controller_title(self,*_):
        title="OpenSERVO42C Studio — Controller {}".format(self.controller_number)
        if self.port.get().strip():title+=" · {} / {}".format(self.port.get().strip(),self.native_address.get())
        self.root.title(title)

    def claim_serial_port(self,device):
        return self.controller_windows is None or self.controller_windows.claim(self,device)

    def release_serial_port(self):
        if self.controller_windows is not None:self.controller_windows.release(self)

    def show_shared_uart_hint(self):
        if self.shared_uart.get():
            self.message.set("Shared requires matching firmware on every controller, one baud rate, unique addresses and a separate reply path to the adapter.")
        else:
            self.message.set("Dedicated adapter selected. Use a separate COM port for each controller.")

    def native_uart_settings(self):
        if self.native is not None or self.connected or self.client is not None:
            self.message.set("Disconnect before changing UART connection settings.");return
        win=tk.Toplevel(self.root);win.title("UART connection");win.transient(self.root)
        frame=ttk.Frame(win,padding=12);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="Match the controller's UartBaud and UartAddr menu values. Factory default UART is off.",wraplength=360).pack(anchor="w",pady=4)
        ttk.Label(frame,text="Baud").pack(anchor="w")
        ttk.Combobox(frame,textvariable=self.native_baud,values=("9600","19200","25000","38400","57600","115200"),state="readonly").pack(fill="x")
        ttk.Label(frame,text="Address").pack(anchor="w",pady=(8,0))
        ttk.Combobox(frame,textvariable=self.native_address,values=tuple("{:02X}".format(i) for i in range(0xe0,0xea)),state="readonly").pack(fill="x")
        ttk.Button(frame,text="OK",command=win.destroy).pack(anchor="e",pady=(8,0))
    def connect_native(self):
        if self.native is not None:
            self.native.reconnect();return
        if self.connected or self.future is not None or self.client is not None or self.factory_window is not None or self.closing:
            self.message.set("Disconnect the other session first.");return
        device=self.port.get().strip()
        if not device:
            self.last_native_attempt="Connect not attempted: no serial port selected."
            self.message.set("Select a serial port first.");return
        opener=self.native_opener
        baud=int(self.native_baud.get());address=int(self.native_address.get(),16)
        if self.controller_windows is not None and self.shared_uart.get():
            if not self.controller_windows.claim(self,device,address=address,baud=baud,open_port=open_serial_port):return
            endpoint=self.shared_endpoint
            opener=lambda port:open_shared_controller(endpoint)
        else:
            if not self.claim_serial_port(device):return
            if opener is open_controller:
                opener=lambda port:open_controller(port,baud,address)
        try:self.native=NativeDashboard(self,device,opener)
        except Exception:
            self.release_serial_port();raise
        self.port_picker.configure(state="disabled");self.baud_picker.configure(state="disabled");self.address_picker.configure(state="disabled")
        if self.controller_windows is not None:self.shared_uart_picker.configure(state="disabled")
        self.disconnect_button.configure(state="normal");self.connect_button.configure(text="Connecting…",state="disabled")
        self.native.start()

    def open_factory_core(self):
        """Explicit protocol choice: never probe legacy by sending framed motion bytes."""
        if self.native is not None:self.message.set("Disconnect controller first.");return
        if self.factory_window is not None:
            self.factory_window.lift();return
        if self.connected or self.future is not None or self.client is not None:
            self.message.set("Disconnect the custom controller before opening Factory core.");return
        device=self.port.get().strip()
        if not device:
            self.message.set("Select a serial port first.");return
        if not self.claim_serial_port(device):return
        # Identification is read-only; no confirmation or motion command.
        self.connection_text.set("CONNECTING")
        self.message.set("Identifying factory-core firmware on "+device+" (115200, E0)…")
        self.root.update_idletasks()
        port=None
        try:
            import serial
            from studio.core.factory_studio import FactoryClient,gui
            port=serial.Serial(port=None,baudrate=115200,timeout=0.5,write_timeout=0.5)
            port.dtr=False;port.rts=False;port.port=device;port.open()
            client=FactoryClient(port)
            client.identify()
            # The panel owns the serial handle until closed. Custom Studio
            # remains disconnected and cannot send commands to that port.
            def released():
                self.factory_window=None
                self.release_serial_port()
                self.connection_text.set("DISCONNECTED")
                self.message.set("Factory-core session closed; motor state not inferred.")
            self.factory_window=gui(client,parent=self.root,on_close=released)
            self.connection_text.set("FACTORY CORE — "+client.interface)
            self.message.set("Connected to "+client.interface+". No motion requested.")
        except Exception as exc:
            if port is not None:
                try:port.close()
                except Exception:pass
            self.release_serial_port()
            self.connection_text.set("DISCONNECTED")
            detail=("Could not identify factory-core on "+device+" at 115200 baud, address E0.\n\n"
                    "Use firmware/OpenSERVO42C-application.hex. "
                    "Check controller UART settings, TX/RX/GND and the selected COM port.\n\n"
                    "Serial error: "+str(exc))
            self.message.set("Factory-core connection failed: "+str(exc))
            messagebox.showerror("Connection failed",detail,parent=self.root)

    def connect(self):
        if self.native is not None:self.message.set("Disconnect controller first.");return
        if self.factory_window is not None:
            self.message.set("Close the Factory core panel before connecting custom firmware.");return
        if self.closing:return
        if self.connected and not self.link_uncertain:return
        if self.connected and self.link_uncertain:
            self.reopen_pending=True;self.disconnect_pending=False
            self.cancel_calibration.set();self.cancel_trial.set()
            self.message.set('Reconnecting: closing the old serial handle after outstanding commands. No motion will resume.')
            return
        if self.future is not None:return
        self.open_connection(self.link_uncertain)

    def open_connection(self,recovering):
        device = self.port.get().strip()
        if not device:
            self.message.set("Select or enter a serial port first.");return
        if not self.claim_serial_port(device):return
        def opening():
            old=self.client;self.client=None
            if old is not None:
                try:old.close()
                except Exception:pass
            self.traffic.event("Opening "+device)
            client = self.opener(device)
            client.traffic=self.traffic
            client.traffic_source="connection"
            try:
                discovery=probe(client)
                groups=profiles.read_groups(client) if discovery[0] is None else None
            except Exception:
                client.close(); raise
            self.client = client
            self.traffic.event("Connection discovery complete: "+str(discovery[:2]))
            return discovery,groups
        self.connection_text.set("CONNECTING")
        self.future = self.worker.submit(opening)
        self.done, self.quiet = (self.on_reconnected if recovering else self.on_connected), False

    def on_reconnected(self,discovery):
        self.connected=True;self.link_uncertain=False
        self.snapshot=None;self.cal_active=False;self.cal_need_step=False;self.lut_active=False;self.trial_monitor=False
        self.clear_settings_review()
        self.cancel_calibration.set();self.cancel_trial.set()
        self.cal_sweep=None;self.cal_sweep_drive=None;self.lut_transfer=None
        self.cal_program_button.configure(state='disabled')
        self.draw_sweep_graph()
        self.reset_readiness('Reconnected — checking controller readiness.')
        self.show_discovery(discovery)
        self.message.set('Reconnected. Previous error and report retained. No operation resumed. Copy full report for live fault information.')

    def on_connected(self, discovery):
        self.connected = True; self.link_uncertain=False; self.snapshot = None; self.clear_history()
        self.clear_settings_review()
        self.last_diagnostic_error="None recorded";self.last_diagnostic_report=""
        self.last_live_report=""
        self.last_good_monitor="No valid monitor snapshot yet."
        self.cancel_calibration.set()
        self.start=time.monotonic()
        self.trials.clear(); self.trial_pending = None; self.trial_monitor=False
        self.trace_rows=[];self.reset_captures(None)
        for group in self.config_vars:
            for var in group: var.set("")
        self.trace_text.set("No recorded trace for this connection.")
        self.calibration_text.set("Calibration not inspected")
        self.cal_text.set("Inspect calibration before starting a new sweep. Uncouple the motor and verify output independently.")
        for var,value in ((self.position,"0"),(self.rate,"5"),(self.torque,"0"),(self.trial_end,""),(self.relative_distance,"10")):var.set(value)
        self.cal_current.set("100");self.reset_readiness()
        self.phase_history.clear();self.phase_last=None;self.phase_sample=None;self.draw_phases()
        self.travel_per_rev.set("")
        self.cal_active=False;self.cal_need_step=False;self.cal_sweep=None;self.cal_sweep_drive=None
        self.lut_active=False;self.lut_transfer=None;self.lut_progress["value"]=0
        self.sweep_progress["value"]=0;self.cal_program_button.configure(state="disabled")
        self.draw_sweep_graph()
        self.trial_text.set('No comparison trials for this connection.')
        self.reset_search()
        self.update_units()
        self.detail_text.set("No diagnostic snapshot")
        self.diagnostic_notice.set("Review the testing guide before bench testing.")
        self.show_discovery(discovery)

    def show_discovery(self, result):
        discovery,groups=result
        self.recovery, version, monitor = discovery
        self.device_version=version
        if monitor is not None:
            family,submode=mode_selection(monitor[0]['mode'])
            self.mode_family.set(family);self.uart_mode.set(submode)
        self.refresh_mode_controls()
        self.refresh_workspace()
        if self.recovery=="Diagnostic firmware":
            self.connection_text.set("BRINGUP / DIAGNOSTICS ONLY")
            self.snapshot=None;self.update_units()
            self.status_text.set("Diagnostic image — motor output inhibited")
            self.action_hint.set("Diagnostics only. Motor output cannot be enabled with this image.")
            self.message.set("BRINGUP detected. Use Copy full report or Save report; rotate the shaft by hand for encoder checks.")
            tabs,advanced,book,page=self.diagnostics_page
            tabs.select(advanced);book.select(page)
        elif self.recovery:
            self.connection_text.set("RECOVERY ONLY")
            self.snapshot=None;self.update_units()
            self.status_text.set(self.recovery+" — normal controls unavailable")
            self.action_hint.set("Inspect the interrupted operation and copy full report.")
            self.message.set("Interrupted commissioning or board fault. Verify hardware; Disable output is available. No commands sent automatically.")
        else:
            self.connection_text.set("CONNECTED {}.{}.{}".format(*version[:3]))
            self.update_monitor(monitor)
            if groups:
                for name,values in groups.items():self.observe_settings(name,values,True)
            self.message.set("Connected. Settings loaded automatically; no writes sent.")

    def disconnect(self):
        if self.native is not None:self.native.disconnect();return
        if self.factory_window is not None:
            self.factory_window.factory_disconnect();return
        self.cancel_dashboard_press()
        if self.lut_active:
            self.abort_lut();return
        if self.cal_active:
            self.stop_calibration();self.message.set("Calibration stop requested; verify output before disconnecting.");return
        if not self.connected:
            return
        if (not self.snapshot or self.snapshot[0]["state"] == 2) and not messagebox.askyesno("Disconnect", "Disconnecting does not stop the motor. Continue?"):
            return
        self.disconnect_pending=True;self.reopen_pending=False
        self.cancel_calibration.set();self.cancel_trial.set()
        self.message.set('Disconnect queued; finishing outstanding serial transaction.')

    def close_client(self):
        old=self.client;self.client=None
        if old is not None:
            try:old.close()
            except Exception:pass

    def on_disconnected(self, _):
        self.release_serial_port()
        self.connected = False; self.snapshot = None; self.trial_monitor=False
        self.traffic.event("Disconnected; retained log available")
        self.traffic_status=None
        self.clear_settings_review()
        self.link_uncertain=False;self.recovery=None;self.connection_text.set("DISCONNECTED")
        self.device_version=None;self.cal_sweep=None;self.cal_sweep_drive=None
        self.cal_program_button.configure(state="disabled");self.draw_sweep_graph()
        self.refresh_mode_controls();self.refresh_workspace()
        self.status_text.set("Disconnected — motor state unknown")
        self.action_hint.set("Connect to inspect the controller.")
        self.reset_readiness("Disconnected — readiness unknown.")
        self.phase_history.clear();self.phase_last=None;self.phase_sample=None;self.draw_phases()
        self.travel_per_rev.set("")
        self.calibration_text.set("No calibration snapshot")
        self.update_units();self.detail_text.set("Disconnected");self.diagnostic_notice.set("No live diagnostics. Review the testing guide.");self.draw_graph()

    def clear_settings_review(self):
        self.settings_review.clear()
        for name in self.settings_notes:self.refresh_settings_note(name)
        self.refresh_pid_preview()

    def refresh_settings_note(self,name):
        if name not in self.settings_notes:return
        index=next(i for i,g in enumerate(GROUPS) if g[0]==name)
        draft=[v.get() for v in self.config_vars[index]]
        self.settings_notes[name].set(self.settings_review.summary(name,draft))
        for i,(var,(_,prev,live,edited)) in enumerate(zip(self.settings_inline.get(name,()),self.settings_review.changes(name,GROUPS[index][3],draft))):
            key=(name,i)
            def fmt(value):
                if key in config_units.FIELDS:return config_units.display(key,value)
                choices={("Protection",6):("Monitor","Warn","Protect"),("Motion",4):("Trapezoid","S-curve"),("Travel",2):("Disabled","Enabled"),("Drive",5):("1.8°","0.9°"),("Drive",6):("Normal","Reversed"),("Drive",8):("L","H","Hold")}
                if key==("Drive",5):return "1.8°" if value==25 else "0.9°"
                return choices[key][value] if key in choices else str(value)
            var.set("Read: —" if live is None else "Read: "+(fmt(live) if prev is None or prev==live else fmt(prev)+" → "+fmt(live))+("  *" if edited!=live else ""))
        if name=="Drive":self.refresh_motor_current()
        self.refresh_config_overview()

    def refresh_config_overview(self):
        if not hasattr(self,"config_overview") or len(self.config_vars)<len(GROUPS):return
        changed=[]
        missing=[]
        for (name,_,_,_),vs in zip(GROUPS,self.config_vars):
            live=self.settings_review.current.get(name)
            if live is None:missing.append(name);continue
            if tuple(v.get() for v in vs)!=tuple(map(str,live)):changed.append(name)
        self.config_overview.set(("Unread: "+", ".join(missing)+". " if missing else "")+("Unapplied: "+", ".join(changed)+"." if changed else "No pending changes in read groups.")+" Applied RAM is not necessarily saved.")

    def observe_settings(self,name,values,fill=False):
        self.settings_review.observe(name,values)
        if fill:
            index=next(i for i,g in enumerate(GROUPS) if g[0]==name)
            self.fill(self.config_vars[index],values)
        self.refresh_settings_note(name)
        if name=="PID":self.refresh_pid_preview()
        if name=="Drive":self.refresh_motor_current()

    def refresh_motor_current(self):
        if not hasattr(self,"motor_current_picker"):return
        live=self.settings_review.current.get("Drive")
        allowed=self.connected and not self.link_uncertain and not self.recovery and not getattr(self,"cal_active",False) and not getattr(self,"lut_active",False)
        self.motor_current_picker.configure(state="normal" if allowed and live and not (self.snapshot and self.snapshot[1]["flags"]&1) else "disabled")
        if not live:
            self.motor_current_picker.configure(values=())
            self.motor_current_status.set("Waiting for controller settings.")
            return
        legacy=not self.device_version or self.device_version[:3]<(0,1,13)
        maximum=min(2047,live[7]-1) if legacy else 3000
        options=sorted(set([live[2]]+list(range(200,maximum+1,200))))
        self.motor_current_picker.configure(values=tuple(str(v) for v in options))
        self.motor_current_status.set("Last read: {} nominal mA | permitted 1–{} | trip {} raw{}".format(live[2],maximum,live[7]," | unapplied edit" if self.motor_current.get()!=str(live[2]) else ""))

    def read_motor_current(self):
        def done(values):
            self.observe_settings("Drive",values)
            self.motor_current.set(str(values[2]))
            self.refresh_motor_current()
            self.message.set("Motor current read from controller. Other editor drafts unchanged.")
        self.submit(lambda c:c.read(p.GET_DRIVE),done)

    def apply_motor_current(self,save=False):
        try:
            value=int(self.motor_current.get())
            live=self.settings_review.current.get("Drive")
            if live is None:raise ValueError("Read the motor current first.")
            legacy=not self.device_version or self.device_version[:3]<(0,1,13)
            commissioning.motor_current_settings(live,value,legacy)
        except (ValueError,TypeError) as exc:
            self.message.set(str(exc));return
        if not messagebox.askyesno("Set motor current","Set nominal current command to {} mA? Output must already be off. Actual winding amperage is not calibrated. Existing trip, PWM and gain limits will not change.{}".format(value," Save all currently applied RAM settings to flash afterward; reference will be invalidated." if save else "")):return
        def work(c):
            monitor,before,actual=commissioning.set_motor_current(c,value,legacy)
            generation=None;error=None
            if save:
                try:
                    generation=commissioning.save(c)
                    if tuple(c.read(p.GET_DRIVE))!=actual:raise ValueError("Drive readback changed after save.")
                except (ValueError,DeviceRejected) as exc:error=str(exc)
                monitor=c.status(),c.run_status()
            return monitor,before,actual,generation,error
        def done(result):
            monitor,before,actual,generation,error=result
            self.observe_settings("Drive",before);self.observe_settings("Drive",actual)
            self.motor_current.set(str(actual[2]))
            self.refresh_motor_current()
            self.reset_readiness("Current changed — check readiness.")
            if error:
                self.last_diagnostic_error=error
                self.message.set("Motor current verified in RAM; flash save failed: "+error)
            elif save:self.message.set("Motor current verified and saved (generation {}). Confirm reference before enabling (older builds require reboot).".format(generation))
            else:self.message.set("Motor current verified in RAM. Not saved to flash.")
            self.update_monitor(monitor)
        self.submit(work,done)

    def read_settings_group(self,name):
        get=next(g for n,g,_,_ in GROUPS if n==name)
        self.submit(lambda c:c.read(get),lambda v:self.observe_settings(name,v,True))

    def fill_profile(self, groups):
        for (name, _, _, _), variables in zip(GROUPS,self.config_vars):
            self.fill(variables,groups[name])

    def read_profile(self):
        def readback(groups):
            for name,values in groups.items():self.observe_settings(name,values,True)
            self.message.set("All settings read into editors. No writes made.")
        self.submit(profiles.read_groups,readback)

    def apply_configuration(self,save=False):
        try:
            desired=profiles.validate({name:tuple(int(v.get()) for v in vs) for (name,_,_,_),vs in zip(GROUPS,self.config_vars)})
            if len(self.settings_review.current)!=len(GROUPS):raise ValueError("Read all settings first.")
            changed={name:values for name,values in desired.items() if values!=self.settings_review.current[name]}
            live_mode=self.snapshot[0]["mode"] if self.snapshot else None
            mode=None # Mode belongs solely to Motor control; never apply a hidden draft.
            if not changed and not save:raise ValueError("No unapplied settings.")
        except (ValueError,TypeError) as exc:self.message.set("Check configuration: "+str(exc));return
        if desired["Drive"][-1]==2 and "Drive" in changed:
            if not self.device_version or self.device_version[:3]<(0,1,5):self.message.set("EN Hold requires matching firmware.");return
        note="Apply "+(", ".join(changed) or "no changed settings")+(" and selected operating mode" if mode is not None else "")+"? Motor output must be off; no motion starts."
        if desired["Drive"][-1]==2:note+=" Hold ignores external EN; independent power cutoff required."
        if save:note+=" Save all applied RAM settings to flash afterward; position reference will be invalidated."
        if not messagebox.askyesno("Confirm configuration",note):return
        baseline=dict(self.settings_review.current)
        def work(c):return commissioning.apply_configuration(c,changed,baseline,mode,save,live_mode)
        def done(result):
            applied,generation,error,monitor=result
            for name,values in applied.items():self.observe_settings(name,values)
            if monitor is not None:self.update_monitor(monitor)
            self.reset_readiness("Configuration changed — check readiness.")
            if error:
                self.last_diagnostic_error=error
                self.message.set("Verified groups: "+(", ".join(applied) or "none")+". "+error)
            elif save:self.message.set("Configuration verified and saved (generation {}). Confirm reference before enabling (older builds require reboot).".format(generation))
            else:self.message.set("Configuration applied and verified in RAM. Not saved.")
        self.submit(work,done)

    def export_profile(self):
        if not self.connected:
            self.message.set("Connect first.");return
        path=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("Controller profile","*.json")])
        if not path:return
        def save_profile(groups):
            with open(path,"w",encoding="utf-8") as f:f.write(profiles.dumps(groups))
            self.message.set("Current RAM settings exported. Calibration and reference are not included.")
        self.submit(profiles.capture,save_profile)

    def import_profile(self):
        path=filedialog.askopenfilename(filetypes=[("Controller profile","*.json")])
        if not path:return
        try:
            with open(path,"r",encoding="utf-8") as f:groups=profiles.loads(f.read(65537))
        except (OSError,ValueError) as exc:
            self.message.set(str(exc));return
        self.fill_profile(groups)
        self.message.set("Profile loaded into editors only. Review drive, EN polarity and travel limits for this machine before applying each group.")

    def command(self, opcode, *values):
        if getattr(self,'native',None) is not None:
            if opcode==p.ACK:self.native.ack();return True
            self.message.set('Use the native controller controls for this command. No independent MOTOR packet sent.');return False
        # Validate locally before queueing; malformed edits must not invalidate
        # a healthy monitor snapshot or send a partial configuration.
        try:
            for name, _, put, _ in GROUPS:
                if opcode == put:
                    values = profiles.validate_group(name, values)
                    break
            if opcode in WRITE_FORMATS:
                WRITE_FORMATS[opcode].pack(*values)
            elif opcode not in NO_PAYLOAD or values:
                raise ValueError("Unsupported command or unexpected parameters")
        except (ValueError, TypeError, OverflowError, struct.error) as exc:
            self.message.set("Check command values: "+str(exc))
            return False
        if opcode==p.SET_DRIVE and values[-1]==2:
            if not self.device_version or self.device_version[:3]<(0,1,5):
                self.message.set("Hold requires matching MOTOR firmware 0.1.5 or newer.");return False
            if not messagebox.askyesno("Confirm EN Hold", "Hold ignores the external EN pin, including the Arduino enable/disable signal. Output still requires explicit Arm. Use an independent power cutoff. Apply this setting?"):
                return False
        for name,get,put,_ in GROUPS:
            if opcode==put:
                def done(result):
                    monitor,before,actual=result
                    self.observe_settings(name,before);self.observe_settings(name,actual)
                    self.update_monitor(monitor)
                    self.message.set(name+" applied to RAM and verified. Not saved to flash.")
                return self.submit(lambda c:commissioning.configure_verified(c,opcode,get,*values),done)
        if opcode in commissioning.SETUP_COMMANDS:
            return self.submit(lambda c:commissioning.configure(c,opcode,*values),self.update_monitor)
        return self.submit(lambda c: c.write(opcode,*values))

    def numeric_command(self, opcode, *values):
        try:
            parsed = tuple(int(v.get()) if isinstance(v, tk.StringVar) else int(v) for v in values)
        except ValueError:
            self.message.set("Enter valid integer values first."); return
        self.command(opcode,*parsed)

    def motion_command(self, opcode, value, lease=None):
        if self.native is not None:self.native.absolute_move();return
        unit=self.motion_unit.get();lead=self.travel_per_rev.get();raw=value.get()
        try:
            if opcode==p.MOVE_ABS:
                count=units.command_counts(raw,unit,lead);args=(count,)
                detail="Absolute target: {} counts".format(count)
            elif opcode==p.SET_RATE:
                count=units.command_counts(raw,unit,lead,-1000000,1000000)
                ms=int(lease.get()) if isinstance(lease,tk.StringVar) else int(lease)
                if not 0<=ms<=65535:raise ValueError("Lease must be 0–65535 ms")
                args=(count,ms);detail="Rate: {} counts/s; lease: {} ms".format(count,ms)
            else:raise ValueError("Unsupported unit-converted command")
        except ValueError as exc:
            self.message.set(str(exc));return
        if unit!="Counts":
            conversion="{} {}{}".format(raw,unit,"/s" if opcode==p.SET_RATE else "")
            if unit in ("Millimeters","Inches"):conversion+=" at {} mm/motor rev".format(lead)
            if not messagebox.askyesno("Confirm converted motion",conversion+"\n"+detail+"\nSend this command?"):
                return
        self.command(opcode,*args)

    def choose_mode(self,_=None):
        if self.native is not None:self.native.controls();return
        family,submode=mode_selection(MODE_LABELS.index(self.mode_choice.get()))
        self.mode_family.set(family);self.uart_mode.set(submode)
        self.refresh_mode_controls()

    def refresh_mode_controls(self):
        if self.native is not None:self.native.controls();return
        selected=mode_id(self.mode_family.get(),self.uart_mode.get())
        self.mode_choice.set(MODE_LABELS[selected])
        active=self.snapshot[0]["mode"] if self.snapshot else None
        self.active_mode.set("Controller mode: "+(MODE_LABELS[active] if active is not None and 0<=active<len(MODE_LABELS) else "unknown"))
        description=MODE_DESCRIPTIONS[self.mode_family.get()]
        if active is not None and active!=selected:description+=" Apply the selection before enabling or commanding motion."
        self.mode_detail.set(description)
        available=self.snapshot is not None and self.connected and not self.recovery and not self.link_uncertain and not getattr(self,"cal_active",False) and not getattr(self,"lut_active",False)
        energized=bool(self.snapshot and self.snapshot[1]["flags"]&1)
        edit=available and not energized
        self.mode_picker.configure(state="readonly" if edit else "disabled")
        self.apply_mode_button.configure(state="normal" if edit and active!=selected else "disabled")
        self.save_mode_button.configure(state="normal" if edit and self.device_version and self.device_version[:3]>=(0,1,4) else "disabled")
        enabled=available and active==selected
        uncal_open=bool(selected==5 and self.device_version and self.device_version[:3]>=(0,1,30) and self.snapshot and not self.snapshot[1]["flags"]&8)
        healthy=bool(enabled and not self.snapshot[0]["faults"] and not self.snapshot[1]["pending_fault"] and self.snapshot[1]["flags"]&4 and (self.snapshot[1]["flags"]&8 or uncal_open))
        self.arm_button.configure(state="normal" if healthy and not energized else "disabled")
        self.zero_button.configure(state="normal" if edit and self.snapshot[1]["flags"]&8 else "disabled")
        for mode,panel in self.motion_panels.items():
            if selected==mode:panel.grid()
            else:panel.grid_remove()
            for button in self.motion_buttons[mode]:
                button.configure(state="normal" if healthy and energized else "disabled")
        if not available:hint="Connect to motor firmware. Controls are unavailable during calibration or link recovery."
        elif active!=selected:hint="Apply the selected mode with output off."
        elif self.snapshot[0]["faults"] or self.snapshot[1]["pending_fault"]:hint="Fault active — "+fault_names(self.snapshot[0]["faults"]|self.snapshot[1]["pending_fault"])+". Check Diagnostics / Calibration."
        elif uncal_open:hint="OPEN: commanded field only, no calibrated position. Monitor policy and no travel limits required; shaft can align when enabled."
        elif not self.snapshot[1]["flags"]&8:hint="Calibration required before enabling."
        elif not energized and selected!=0 and not self.snapshot[1]["flags"]&32:hint="With motor off, set current position to zero to establish a reference (only if mechanically safe)."
        elif not energized:hint="Output disabled. Review settings, then Enable motor."
        else:hint="Output active — use the direction controls below." if selected in (1,2,3) else "Output active — monitor the selected mode."
        self.control_hint.set(hint)
        self.refresh_dashboard_controls()

    def refresh_dashboard_controls(self):
        available=self.connected and self.snapshot is not None and not self.link_uncertain and not self.recovery and not getattr(self,"cal_active",False) and not getattr(self,"lut_active",False)
        s,r=self.snapshot if self.snapshot else ({},{"flags":0,"pending_fault":0})
        active=bool(r["flags"]&1)
        selected=mode_id(self.mode_family.get(),self.uart_mode.get())
        external=selected not in (1,2,3)
        uncal_open=bool(selected==5 and self.device_version and self.device_version[:3]>=(0,1,30))
        ready=available and not s.get("faults") and not r["pending_fault"] and r["flags"]&4 and (r["flags"]&8 or uncal_open) and (not external or s.get("mode")==selected)
        serial_motion=ready and active and s.get("mode") in (1,2,3) and s.get("mode")==selected and r["flags"]&47==47
        # The increment/hold selector applies only to UART Position.
        if selected==1:
            if not self.increment_row.winfo_manager():self.increment_row.pack(fill="x",pady=(0,5),before=self.motion_panels[1].master)
        else:self.increment_row.pack_forget()
        self.dashboard_enable.configure(text="Enable motor" if external else "Enable PC control",state="normal" if ready and not active else "disabled")
        for button in (self.dashboard_reverse,self.dashboard_forward):button.configure(state="normal" if serial_motion else "disabled")
        self.dashboard_stop.configure(state="normal" if self.connected else "disabled")
        if not available:hint="Connect to motor firmware. Output state may be unknown."
        elif s.get("faults") or r["pending_fault"]:
            hint="Fault {} / pending {} — ".format(s["faults"],r["pending_fault"])
            hint+=("calibration required." if s["faults"]==8 and not r["flags"]&8 else "open Diagnostics.")
        elif external and selected!=s.get("mode"):hint="Apply the selected mode before enabling."
        elif not ready:hint="Calibration or current feedback unavailable."
        elif active:
            detail={1:"Hold: release to stop; numeric increment: one move per click.",2:"Direction buttons start continuous rotation; STOP disables output.",3:"Direction buttons start a timed jog; STOP disables output."}
            hint="Output ON — "+(detail[s["mode"]] if serial_motion else "use the selected mode controls.")
        elif selected!=s.get("mode"):hint="Enable PC control for dashboard motion, or use Motor setup for external control."
        else:hint="Output OFF — enable the selected mode." if external else "Output OFF — Enable PC control for dashboard motion."
        self.dashboard_hint.set(hint)

    def enable_pc_control(self):
        if self.native is not None:self.native.toggle_motor();return
        needs_zero=bool(self.snapshot and (self.snapshot[0]["position_lost"] or not self.snapshot[1]["flags"]&32))
        extra="\n\nConfirm the motor is stationary and uncoupled and its present shaft position may be set to local zero. This is not allowed with travel limits." if needs_zero else ""
        selected=mode_id(self.mode_family.get(),self.uart_mode.get())
        if selected not in (1,2,3):
            self.arm();return
        mode=selected
        if not messagebox.askyesno("Enable PC control","Select {} and enable dashboard motion (no rotation command yet). Confirm clearance, appropriate current and independent hardware stop. External EN may be ignored in Hold.".format(MODE_LABELS[mode])+extra):return
        def done(monitor):
            family,submode=mode_selection(monitor[0]["mode"]);self.mode_family.set(family);self.uart_mode.set(submode)
            self.update_monitor(monitor);self.message.set("PC control enabled. Use Dashboard direction buttons.")
        self.submit(lambda c:commissioning.enable_pc_control(c,needs_zero,mode=mode),done)

    def dashboard_jog(self,direction):
        if self.native is not None:self.native.move_steps(direction);return
        if not self.snapshot:return
        mode=self.snapshot[0]["mode"]
        if mode in (2,3):self.quick_motion(mode,direction);return
        if mode!=1:return
        if self.step_increment.get()=="Hold":return # keyboard invoke cannot latch continuous motion
        steps=int(self.step_increment.get())
        self.submit(lambda c:commissioning.step_increment(c,steps,direction),lambda result:self.message.set(result))

    def start_dashboard_press(self,event,direction):
        if self.native is not None:return self.native.hold_press(direction) if str(event.widget.cget("state"))!="disabled" else None
        if not self.snapshot or self.snapshot[0]["mode"]!=1 or self.step_increment.get()!="Hold":return None # normal ttk click
        if str(event.widget.cget("state"))=="disabled" or self.jog_press is not None:return "break"
        if not self.device_version or self.device_version[:3]<(0,1,17):
            self.message.set("Hold requires MOTOR firmware 0.1.17 or newer.");return "break"
        event.widget.focus_set()
        self.jog_press=(Event(),direction)
        self.renew_dashboard_jog()
        return "break"

    def renew_dashboard_jog(self):
        self.jog_timer=None
        if self.jog_press is None:return
        token,direction=self.jog_press
        if self.link_uncertain or not self.connected or not self.snapshot or self.snapshot[0]["faults"] or not self.snapshot[1]["flags"]&1:
            self.cancel_dashboard_press();return
        try:rate=commissioning.rpm_counts(self.rate.get())*direction
        except ValueError as exc:self.message.set(str(exc));self.cancel_dashboard_press();return
        # Do not queue renewal behind any transaction. The firmware lease expires if the link stalls.
        if self.future is None and self.pending is None:self.submit(lambda c:commissioning.hold_jog(c,rate,token.is_set),quiet=True)
        self.jog_timer=self.root.after(150,self.renew_dashboard_jog)

    def end_dashboard_press(self,event=None):
        if self.native is not None:return self.native.hold_release()
        if self.jog_press is not None:
            self.cancel_dashboard_press();return "break"
        if self.snapshot and self.snapshot[0]["mode"]==1 and self.step_increment.get()=="Hold":return "break"
        return None

    def cancel_dashboard_press(self,event=None):
        if self.native is not None:
            # Leaving a jog button (including a focus change) is a normal
            # release, not an explicit motor Disable. The native stop path
            # still inhibits output if a safe stationary state cannot be verified.
            self.native.hold_release();return
        if self.jog_timer is not None:self.root.after_cancel(self.jog_timer);self.jog_timer=None
        if self.jog_press is None:return
        token,_=self.jog_press;token.set();self.jog_press=None
        if self.connected and not self.link_uncertain:
            if self.pending is None or not self.pending[2]:
                self.submit(lambda c:c.write(p.SET_RATE,0,0),urgent=True)

    def quick_motion(self,mode,direction):
        # Explicit directional actions; never switch modes or arm implicitly.
        try:
            if mode==1:
                magnitude=units.command_counts(self.relative_distance.get(),self.motion_unit.get(),self.travel_per_rev.get(),1,2**31-1)
                value=magnitude*direction;lease=0
            else:
                value=commissioning.rpm_counts(self.rate.get())*direction
                lease=int(self.lease.get()) if mode==3 else 0
                if mode==3 and not 1<=lease<=65535:raise ValueError("Jog duration must be 1–65535 ms.")
        except (ValueError,TypeError) as exc:self.message.set(str(exc));return
        self.submit(lambda c:commissioning.directional_motion(c,mode,value,lease),lambda result:self.message.set(result))

    def stop_motion(self,mode):
        if not self.connected or self.link_uncertain:return
        opcode=p.SET_TORQUE if mode==4 else p.SET_RATE
        # A stop can take precedence over an in-progress poll. It is still
        # a serial command, not a replacement for the independent stop.
        self.submit(lambda c:c.write(opcode,0,0),urgent=True)

    def apply_operating_mode(self,save=False):
        if self.native is not None:self.native.apply_mode();return
        selected=mode_id(self.mode_family.get(),self.uart_mode.get())
        if save and (not self.device_version or self.device_version[:3]<(0,1,4)):
            self.message.set("Persistent mode selection requires matching 0.1.4 or newer firmware.");return
        if save and not messagebox.askyesno("Save operating mode","Save the selected mode and current applied configuration? Output remains inhibited; the reference will be invalidated."):
            return
        def work(c):
            status,run=commissioning.configure(c,p.SELECT_MODE,selected)
            if status["mode"]!=selected:raise ValueError("Mode readback did not match the request.")
            generation=commissioning.save(c) if save else None
            return (c.status(),c.run_status()),generation
        def done(result):
            monitor,generation=result
            self.update_monitor(monitor)
            self.message.set("Mode applied; motor remains disabled." if generation is None else "Mode and settings saved (generation {}). Motor remains disabled.".format(generation))
        self.submit(work,done)

    def arm(self):
        if self.native is not None:self.native.enable();return
        if not self.snapshot or mode_id(self.mode_family.get(),self.uart_mode.get())!=self.snapshot[0]["mode"]:
            self.message.set("Apply the selected mode and verify readback before enabling.");return
        extra="\n\nOPEN without calibration: the shaft can move to align with the commanded field. No measured position, following or travel protection is available. Use an uncoupled motor, Monitor policy and independent stop." if self.snapshot[0]["mode"]==5 and not self.snapshot[1]["flags"]&8 else ""
        if messagebox.askyesno("Arm motor", "Confirm safe clearance, current settings and independent stop. In EN Hold mode the external EN pin cannot stop the motor. Enable motor output?"+extra):
            self.submit(commissioning.arm_motor,self.update_monitor)

    def apply_save(self,opcode,variables):
        try:
            values=tuple(int(v.get()) for v in variables)
            name=next(name for name,_,put,_ in GROUPS if put==opcode)
            values=profiles.validate_group(name,values)
        except (ValueError,TypeError,StopIteration) as exc:
            self.message.set("Check settings: "+str(exc));return
        if opcode==p.SET_DRIVE and values[-1]==2:
            if not self.device_version or self.device_version[:3]<(0,1,5):
                self.message.set("Hold requires matching MOTOR firmware 0.1.5 or newer.");return
            if not messagebox.askyesno("Confirm EN Hold","External EN cannot disable the motor in Hold. Explicit Arm and an independent power cutoff are required. Continue?"):return
        if not messagebox.askyesno("Apply and save "+name,"Apply the displayed settings, verify them and save to controller flash? Motor output must already be off. No motion will start."):return
        def work(c):
            get=next(g for _,g,put,_ in GROUPS if put==opcode)
            monitor,before,actual=commissioning.configure_verified(c,opcode,get,*values)
            try:generation=commissioning.save(c)
            except (ValueError,DeviceRejected) as exc:return before,actual,None,str(exc)
            return before,actual,generation,None
        def done(result):
            before,actual,generation,error=result
            self.observe_settings(name,before);self.observe_settings(name,actual)
            self.reset_readiness("Check calibration readiness.")
            if error:
                self.last_diagnostic_error=error
                self.message.set("RAM verified; flash save failed: "+error)
            else:self.message.set("Settings applied, read back and saved (generation {}). Confirm reference before enabling (older builds require reboot).".format(generation))
        self.submit(work,done)

    def save(self):
        if not self.connected or self.link_uncertain or self.recovery or self.cal_active or self.lut_active:
            self.message.set("Connect to motor firmware and finish any active operation before saving.");return
        if not messagebox.askyesno("Save settings", "Save the settings currently applied to the controller, not unapplied editor changes. Studio automatically inhibits EN, verifies output is off, and checks hardware faults. Saving invalidates the position reference. Continue?"):
            return
        def write(c):
            return [],commissioning.save(c)
        def done(result):
            reasons,generation=result
            if reasons:
                self.message.set("Settings not saved: "+" ".join(reasons));return
            self.reset_readiness("Settings saved. Calibration can start without reboot. Confirm reference before enabling.")
            self.message.set("Settings saved (generation {}). Calibration does not require reboot. Confirm reference before enabling (older builds require reboot).".format(generation))
        self.submit(write,done)

    def log_ui_exception(self,kind,value,tb):
        detail="".join(traceback.format_exception(kind,value,tb))
        self.last_connection_error=detail
        try:
            self.ui_error_path.parent.mkdir(parents=True,exist_ok=True)
            self.ui_error_path.write_text(detail,encoding="utf-8")
        except OSError:pass
        self.message.set("Studio interface error: "+str(value)+". Open Diagnostics → Copy active errors.")
    def copy_connection_error(self):
        # Read only existing snapshots and captured exceptions. Copying
        # diagnostics never sends a serial command or changes motor state.
        lines=["OpenSERVO42C Studio — active errors",
               "Report time: "+time.strftime("%Y-%m-%d %H:%M:%S %z"),
               "Connection: "+self.connection_text.get(),
               "Selected port: "+(self.port.get() or "(none)")+" / "+self.native_baud.get()+" baud / address "+self.native_address.get(),
               "Last native connection attempt: "+self.last_native_attempt]
        session=self.native
        lines.extend(("", "Current controller errors and warnings:"))
        if session is not None:
            if session.live is not None:
                lines.append("Readback captured at "+diagnostic_report.native_readback_time(session.live))
                lines.extend(diagnostic_report.native_error_lines(session.live))
            elif session.cal_busy:
                lines.append("Calibration in progress; normal fault readback temporarily unavailable.")
            else:
                lines.append("Controller state unknown; no current fault readback.")
            if session.live is None and session.cached is not None:
                lines.append("Last known controller errors and warnings (cached, not confirmed active):")
                lines.append("Readback captured at "+diagnostic_report.native_readback_time(session.cached))
                lines.extend(diagnostic_report.native_error_lines(session.cached))
            if session.last_error:
                lines.extend(("", "Last native transaction error or warning (may have cleared):",session.last_error))
        elif self.connected and not self.link_uncertain and self.snapshot:
            status,run=self.snapshot
            faults=fault_names(status.get("faults",0))
            pending=fault_names(run.get("pending_fault",0))
            warnings=fault_names(status.get("warnings",0))
            lines.extend(("Faults: "+faults,"Pending faults: "+pending,"Warnings: "+warnings))
        else:
            lines.append("No current controller fault readback available.")
            if self.last_native_errors:
                lines.append("Last native controller errors and warnings (cached, not confirmed active):")
                lines.extend(self.last_native_errors)
        if self.last_connection_error:
            lines.extend(("", "Last connection or Studio interface exception (may have cleared):",self.last_connection_error))
        if self.last_diagnostic_error not in ("","None recorded"):
            lines.extend(("", "Last diagnostic transaction error (may have cleared):",self.last_diagnostic_error))
        lines.extend(("", "Last displayed message (context):",self.message.get()))
        self.root.clipboard_clear();self.root.clipboard_append("\n".join(lines))
        self.message.set("Active errors and last recorded exceptions copied.")
    def cancel_pump(self,event):
        if event.widget is self.root and self.pump_timer is not None:
            self.root.after_cancel(self.pump_timer)
            self.pump_timer=None
    def pump(self):
        self.pump_timer=None
        if self.native is not None:
            # A Tk rendering exception must not permanently stop dispatching
            # serial completions, including queued Disable and window close.
            try:
                self.native.pump()
            except Exception as exc:
                self.log_ui_exception(type(exc),exc,exc.__traceback__)
            finally:
                self.pump_timer=self.root.after(15,self.pump)
            return
        if self.future is not None and self.future.done():
            failed = False
            future, done, quiet = self.future, self.done, self.quiet
            self.future = None
            try:
                value = future.result()
                if not quiet: self.message.set("Command completed.")
                if done: done(value)
            except Exception as exc:
                failed = True
                self.last_diagnostic_error=str(exc)
                self.traffic.event("Studio transaction failed: "+str(exc),True)
                if isinstance(exc,LinkError) and self.connected:
                    self.link_uncertain=True;self.cancel_dashboard_press();self.connection_text.set("LINK LOST / UNKNOWN")
                    self.reset_readiness("Link lost — readiness unknown.")
                    self.phase_sample=None;self.draw_phases()
                elif not self.connected:
                    if self.client is None:self.release_serial_port()
                    self.connection_text.set("DISCONNECTED — retry Connect controller")
                if self.trial_monitor:
                    self.trial_monitor=False
                    self.trial_text.set("Trial monitoring stopped: "+str(exc)+". Verify motor state; retrieve or clear the pending trial.")
                if self.lut_active:
                    self.lut_active=False
                    self.cal_text.set("LUT transfer interrupted: "+str(exc)+". Calibration may be invalid; inspect and restart from the beginning. No write retried.")
                    if self.pending is None or not self.pending[2]:
                        self.pending=(lambda c:c.write(p.LUT_ABORT),None,True,True)
                if self.cal_active:
                    self.cal_active=False;self.cal_need_step=False
                    self.reset_readiness("Calibration interrupted — refresh checks.")
                    self.cal_text.set("Calibration interrupted: "+str(exc)+". Verify output independently.")
                    if self.pending is None or not self.pending[2]:
                        self.pending=(lambda c:c.write(p.CAL_STOP),None,True,True)
                self.message.set(str(exc)); self.snapshot = None
                self.status_text.set("Controller state unknown — verify output independently.")
                self.action_hint.set("Controller state unknown. Verify output independently and copy full report.")
                self.telemetry_text.set("Raw encoder —  |  ADC —  |  Physical EN —")
                self.refresh_mode_controls();self.refresh_workspace()
                self.update_units();self.draw_graph()
            if self.pending is not None:
                action, callback, urgent, internal = self.pending; self.pending = None
                if urgent or (not failed and not self.closing and not self.reopen_pending and not self.disconnect_pending):
                    self.submit(action, callback, urgent=urgent, internal=internal)
        if not self.closing and self.future is None and (self.reopen_pending or self.disconnect_pending):
            reopen=self.reopen_pending
            self.reopen_pending=False;self.disconnect_pending=False
            self.connected=False
            if reopen:
                self.open_connection(True)
            else:
                self.future=self.worker.submit(self.close_client)
                self.done,self.quiet=self.on_disconnected,False
        elif self.closing:
            if self.future is None:
                if self.connected:
                    self.submit(lambda c: self.close_client(), self.on_disconnected, internal=True)
                    self.connected = False
                else:
                    self.worker.shutdown(wait=False)
                    if self.controller_windows is None:self.root.destroy()
                    else:self.controller_windows.close(self)
                    return
        elif self.connected and self.future is None and self.lut_active:
            transfer=self.lut_transfer
            self.submit(lambda c:transfer.advance(c),self.lut_advance,True,internal=True)
        elif self.connected and not self.link_uncertain and self.future is None and time.monotonic() >= self.next_poll:
            self.next_poll = time.monotonic() + 0.25
            if self.recovery=="Diagnostic firmware":
                self.next_poll=time.monotonic()+1.0
                self.read_diagnostics(quiet=True)
            elif self.recovery:
                def discover(c):
                    result=probe(c)
                    return result,profiles.read_groups(c) if result[0] is None else None
                self.submit(discover,self.show_discovery,True,internal=True)
            elif self.cal_active:
                self.next_poll=time.monotonic()+.10
                if self.cal_need_step:
                    self.cal_need_step=False
                    self.submit(lambda c:c.write(p.CAL_STEP),quiet=True,internal=True)
                else:
                    self.submit(lambda c:c.read(p.CAL_STATUS),self.calibration_sample,True,internal=True)
            elif self.trial_monitor and self.trial_pending is not None:
                capture=self.trial_pending
                self.submit(lambda c:(inspect_trial(c,capture),c.status(),c.run_status()),lambda result:self.trial_progress(capture,result),True)
            elif self.cal_tree.winfo_ismapped():
                self.next_poll=time.monotonic()+1.0
                self.check_calibration(quiet=True)
            elif self.phase_canvas.winfo_ismapped():
                self.read_phases(quiet=True)
            else:
                self.submit(lambda c: (c.status(),c.run_status(),c.read(p.GET_BENCH)), self.update_dashboard, True)
        self.pump_timer=self.root.after(50,self.pump)

    def update_monitor(self, data):
        self.snapshot = data
        s, r = data
        signature=(s["state"],s["mode"],s["faults"],s["observed"],s["warnings"],r["pending_fault"],r["flags"])
        if signature!=self.traffic_status:
            self.traffic_status=signature
            self.traffic.event("Controller state={} mode={} faults={} observed={} warnings={} pending={} flags=0x{:02X}".format(*signature),bool(s["faults"] or r["pending_fault"]))
        self.refresh_mode_controls();self.refresh_workspace()
        states = ("Off", "Ready", "Active", "Fault")
        state = states[s["state"]] if s["state"] < len(states) else "Unknown"
        mode = MODE_LABELS[s["mode"]] if 0<=s["mode"]<len(MODE_LABELS) else "Unknown"
        self.status_text.set("{} · {} · PWM {} · EN {} · Reference {}\nActual {:,}   Target {:,}   Speed {:,} counts/s   Load {:.1f}%\nFaults: {}   Pending: {}   Missed ticks: {}".format(state,mode,"on" if r["flags"]&1 else "off","on" if r["flags"]&2 else "off","valid" if r["flags"]&32 else "unconfirmed",s["actual"],s["target"],s["speed_counts_s"],s["load_permille"]/10,fault_names(s["faults"]),fault_names(r["pending_fault"]),r["missed_ticks"]))
        if not r["flags"]&8:
            lines=self.status_text.get().splitlines();lines[1]="Calibrated position / speed unavailable   Load {:.1f}%".format(s["load_permille"]/10)
            self.status_text.set("\n".join(lines))
        self.status_text.set(self.status_text.get()+"\nWarnings: {}   Observed: {}   ADC: {}   Phase: {}".format(fault_names(s["warnings"]),fault_names(s["observed"]),"fresh" if r["flags"]&4 else "not fresh","valid" if r["flags"]&8 else "invalid"))
        self.last_good_monitor=time.strftime("%H:%M:%S")+"\n"+self.status_text.get()+"\nRuntime tick: {} | ADC completions: {}".format(r["tick"],r["adc_count"])
        if r["flags"]&p.RUN_SOFTWARE_HOLD:self.status_text.set(self.status_text.get()+"\nSetup inhibit: ACTIVE (physical EN cannot override it)")
        self.action_hint.set(visuals.next_action(s,r))
        if s["faults"]&~72 or r["pending_fault"]:
            self.setup_state.set("Hardware fault — output inhibited");self.setup_detail.set("Check current feedback and use Prepare & save configuration when healthy.")
        elif s["mode"]==5 and r["flags"]&1 and not r["flags"]&8:
            self.setup_state.set("OPEN — motor energized");self.setup_detail.set("Commanded field only. Calibrated position and travel protection unavailable. Use independent stop.")
        elif not r["flags"]&8:
            self.setup_state.set("Calibration required" if not s["faults"] else "Feedback fault — {}".format(fault_names(s["faults"])));self.setup_detail.set("Output inhibited. Inspect raw sensor and calibration table; restore the original same-board table or calibrate.")
        elif r["flags"]&1:
            self.setup_state.set("Motor energized");self.setup_detail.set("Use Disable output to stop; hardware stop remains independent.")
        elif r["flags"]&p.RUN_SOFTWARE_HOLD:
            self.setup_state.set("Safe setup — output inhibited");self.setup_detail.set("Edit and save settings. Explicit Arm releases inhibit subject to the selected EN mode.")
        else:
            self.setup_state.set("Output disabled");self.setup_detail.set("Review reference and travel limits before arming.")
        self.update_units()
        if r["flags"]&8:self.history.append((time.monotonic()-self.start,s["actual"],s["target"],s["speed_counts_s"],s["load_permille"]))
        if not self.graph_paused.get() and self.graph.winfo_ismapped():
            self.draw_graph()

    def update_dashboard(self,data):
        s,r,bench=data;self.update_monitor((s,r))
        b=dict(zip(p.BENCH_FIELDS,bench));flags=b["flags"]
        self.raw_angle=b["raw_angle"] if flags&2 else None
        self.telemetry_text.set("Raw encoder: {}  |  ADC: {}  |  Physical EN pin: {}".format("{:.1f}°".format(self.raw_angle*360/16384) if self.raw_angle is not None else "invalid","fresh" if flags&8 else "stale / invalid","HIGH" if flags&4 else "LOW"))
        self.encoder_dial.delete("all");self.encoder_dial.create_oval(7,7,71,71,outline="#718198",width=2)
        for i in range(12):
            import math
            a=i*math.pi/6
            self.encoder_dial.create_line(39+26*math.sin(a),39-26*math.cos(a),39+31*math.sin(a),39-31*math.cos(a),fill="#aebccd")
        if self.raw_angle is not None:
            a=self.raw_angle*2*math.pi/16384
            self.encoder_dial.create_line(39,39,39+25*math.sin(a),39-25*math.cos(a),fill="#66bdf7",width=3)
        self.encoder_dial.create_oval(36,36,42,42,fill="#aebccd",outline="")

    def scroll_workspace(self,event):
        widget=event.widget
        if isinstance(widget,(tk.Text,ttk.Treeview,tk.Listbox)):return None
        delta=getattr(event,"delta",0)
        number=getattr(event,"num",0)
        direction=-1 if number==4 else 1 if number==5 else -max(1,abs(int(delta/120))) if delta>0 else max(1,abs(int(delta/120))) if delta<0 else 0
        while widget is not None:
            if isinstance(widget,tk.Canvas) and widget.cget("scrollregion"):
                lo,hi=widget.yview()
                if hi-lo<.999:
                    if direction:widget.yview_scroll(direction*3,"units")
                    return "break"
            widget=getattr(widget,"master",None)
        return None

    def show_linear_units(self):
        if self.display_unit.get() in ("Millimeters","Inches"):self.linear_units_frame.pack(side="left")
        else:self.linear_units_frame.pack_forget()

    def update_units(self):
        if self.native is not None:self.native.units();self.native.graph();return
        if not self.snapshot:
            for var in self.metric_vars: var.set("—")
            self.unit_text.set("No current position data. Graph and CSV use counts.");return
        s,run=self.snapshot
        if not run["flags"]&8:
            for var in self.metric_vars[:4]:var.set("—")
            self.metric_vars[4].set("{:.1f}%".format(s["load_permille"]/10))
            self.unit_text.set("Calibrated position and speed unavailable. Raw encoder dial remains available.");return
        try:
            values=metric_values(s,self.display_unit.get(),self.travel_per_rev.get())
            for var,value in zip(self.metric_vars,values):var.set(value)
            self.unit_text.set("Position readouts use selected units. Speed is RPM. Graph and CSV use native counts.")
        except ValueError as exc:
            for var in self.metric_vars:var.set("—")
            self.unit_text.set(str(exc))

    def update_drive_summary(self):
        if len(self.config_vars)<4:return
        v=self.config_vars[3]
        self.drive_summary_text.set(drive_summary(v[0].get(),v[5].get(),self.travel_per_rev.get()))

    def move_relative(self):
        try:
            delta=units.command_counts(self.relative_distance.get(),self.motion_unit.get(),self.travel_per_rev.get())
            if not delta:raise ValueError("Enter a nonzero relative distance.")
        except ValueError as exc:
            self.message.set(str(exc));return
        if not self.connected or self.link_uncertain or self.recovery:
            self.message.set("Connect to the motor controller first.");return
        if not messagebox.askyesno("Relative move","Move {} {} from the position read immediately before the command? Confirm clearance and independent stop.".format(self.relative_distance.get(),self.motion_unit.get())):return
        def move(c):
            status=c.status()
            run=c.run_status()
            target=relative_target(status,run,delta)
            c.write(p.MOVE_ABS,target)
            return target
        self.submit(move,lambda target:self.message.set("Relative move accepted. Target: {} counts.".format(target)))

    def zero_position(self):
        if self.native is not None:self.native.zero();return
        if not self.snapshot or self.snapshot[0]["state"]!=0 or self.snapshot[1]["flags"]&1:
            self.message.set("Disable motor output and resolve faults before setting zero.");return
        if messagebox.askyesno("Set reference","Set the present shaft position to zero? Studio will inhibit EN while setting the reference. Previously configured absolute travel limits must still match the physical reference."):
            self.submit(commissioning.zero_reference,self.update_monitor)

    def inspect_calibration(self):
        self.submit(lambda c:c.read(p.GET_CALIBRATION),self.show_calibration,internal=self.recovery in ("Diagnostic firmware","Bench diagnostics only") and not self.link_uncertain)

    def open_console(self):
        if self.console_window is not None and self.console_window.winfo_exists():
            self.console_window.lift();return
        window=tk.Toplevel(self.root);window.title("SERVO42C serial console")
        window.geometry("980x540");window.minsize(580,320);window.configure(background=theme.BACKGROUND)
        self.console_window=window
        ConsolePanel(window,self,popup=True).pack(fill="both",expand=True)

    def send_console(self,text,allow_write=False,callback=None):
        try:op,values=console.parse(text)
        except ValueError as exc:
            self.message.set(str(exc));self.traffic.event("Console input rejected: "+str(exc),True);return False
        reading=op in console.READ_FORMATS
        if not self.connected or self.link_uncertain or self.cal_active or self.lut_active or self.trial_monitor or self.reopen_pending or self.disconnect_pending:
            self.message.set("Console unavailable during an owned operation or uncertain link. Stop or reconnect first.");return False
        if self.recovery and (not reading or self.recovery not in ("Diagnostic firmware","Bench diagnostics only")):
            self.message.set("Only diagnostic reads are available in recovery; use the dedicated recovery controls.");return False
        if not reading:
            if not allow_write:self.message.set("Enable Allow writes for an explicit write command.");return False
            if not messagebox.askyesno("Confirm console write","Send {} {}? This is a native controller command. It may change settings or energize/move the motor. Confirm clearance and independent hardware stop. No write will be retried.".format(NAMES().get(op,op),values)):return False
        def done(result):
            value,monitor,group,error=result
            if error:
                self.last_diagnostic_error=error;self.message.set(error)
                if callback:callback(error)
                return
            if group:
                name,before,actual=group
                self.observe_settings(name,before);self.observe_settings(name,actual,True)
            if monitor is not None:
                if op==p.SELECT_MODE:
                    family,submode=mode_selection(monitor[0]["mode"]);self.mode_family.set(family);self.uart_mode.set(submode)
                self.update_monitor(monitor)
                self.reset_readiness("Console changed controller state — refresh checks.")
            result="Console {}: {}".format(NAMES().get(op,op),value)
            self.message.set(result)
            if callback:callback(result)
        return self.submit(lambda c:console.execute(c,op,values),done,urgent=op==p.DISABLE,internal=bool(self.recovery and reading))

    def open_diagnostic_guide(self):
        window=tk.Toplevel(self.root);window.title("Diagnostics — bench testing and issue reporting")
        window.geometry("720x540");window.configure(background=theme.BACKGROUND)
        frame=ttk.Frame(window,padding=10);frame.pack(fill="both",expand=True)
        text=tk.Text(frame,wrap="word",background=theme.PLOT,foreground="#e2e8ef",padx=10,pady=8)
        scroll=ttk.Scrollbar(frame,command=text.yview);text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
        text.insert("1.0",diagnostic_report.TEST_GUIDE);text.configure(state="disabled")
        ttk.Button(window,text="Close",command=window.destroy).pack(pady=6)

    def copy_diagnostics(self,save=False):
        if self.native is not None:self.native.report(save);return
        # Preserve the failure before any subsequent successful read replaces it.
        context="\n".join((
            "OpenSERVO42C Studio diagnostic report (commissioning v2)",
            "Report time: "+time.strftime("%Y-%m-%d %H:%M:%S %z"),
            "Connection: "+self.connection_text.get(),
            "Last message: "+self.message.get(),
            "Last transaction error: "+self.last_diagnostic_error,
            "Serial port: "+(self.port.get() or "(none selected)"),
            "Last native connection attempt: "+self.last_native_attempt,
            "Last native connection or interface error (historical):\n"+(self.last_connection_error or "None recorded"),
            "Host transactions: {} | Read retries: {} | Last request: {} | Last reply: {}".format(getattr(self.client,"transactions","unknown"),getattr(self.client,"read_retries","unknown"),getattr(self.client,"last_request",None),getattr(self.client,"last_reply",None)),
            "Last good status (cached, not live):\n"+getattr(self,"last_good_monitor","No valid snapshot yet."),
            "Calibration current entered: "+self.cal_current.get(),
            "Disagreement limit entered: "+self.cal_hysteresis.get(),
            "Calibration workflow: "+self.cal_text.get(),
            "Last displayed readiness (may be stale):\n"+self.cal_ready_text.get(),
            "Displayed status: "+self.status_text.get(),
            "Calibration inspection: "+self.calibration_text.get(),
            "Displayed hardware snapshot: "+self.detail_text.get()))
        def copy(report):
            report+="\n\nRecent serial transactions (important; full log available separately):\n"+export_traffic(self.traffic,"Important",limit=100)
            report+="\n\nRecent background snapshots:\n"+export_traffic(self.traffic,"Background polling",limit=20)
            self.last_diagnostic_report=report
            if save:
                path=filedialog.asksaveasfilename(defaultextension=".txt",initialfile="SERVO42C-diagnostics.txt",filetypes=[("Text report","*.txt")])
                if not path:return
                try:
                    with open(path,"w",encoding="utf-8") as handle:handle.write(report+"\n")
                except OSError as exc:
                    self.message.set("Could not save diagnostics: "+str(exc));return
                self.message.set("Diagnostic report saved. Review before attaching to a GitHub issue.")
            else:
                self.root.clipboard_clear()
                self.root.clipboard_append(report)
                self.message.set("Diagnostics copied. Review for private information before attaching to a GitHub issue.")
        if not self.connected or self.link_uncertain or self.cal_active or self.lut_active:
            cached=self.last_live_report
            native_context=""
            if self.last_native_errors:
                native_context="\n\nLast native controller errors and warnings (cached, not confirmed active):\n"+"\n".join(self.last_native_errors)
            copy(context+"\n\nLive read unavailable; no commands sent.\n"+("CACHED earlier readings, not current:\n"+cached if cached else "No earlier legacy live readings available.")+native_context)
            return
        try:current=int(self.cal_current.get())
        except ValueError:current=0
        def completed(result):
            report,checks,limit,link_error=result
            if link_error:
                self.link_uncertain=True;self.connection_text.set("LINK LOST / UNKNOWN")
                self.last_diagnostic_error=link_error;self.reset_readiness("Link lost — readiness unknown.")
                self.phase_sample=None;self.draw_phases()
                self.snapshot=None;self.refresh_mode_controls();self.refresh_workspace()
                self.status_text.set("Controller state unknown — verify output independently.")
                self.telemetry_text.set("Raw encoder —  |  ADC —  |  Physical EN —")
                self.update_units();self.draw_graph()
            elif checks is not None and not self.recovery:
                self.cal_ready_limit=limit;self.cal_checks=checks;self.update_cal_current()
            self.last_live_report=report
            copy(context+"\n\nLive controller readings:\n"+report)
        if not self.submit(lambda c:diagnostic_report.collect_snapshot(c,current),completed,internal=True):
            copy(context+"\n\nController busy; no additional reads sent.")
    def capture_bench_csv(self):
        if not self.connected or self.link_uncertain or self.recovery!="Diagnostic firmware":
            self.message.set("Connect to BRINGUP firmware for a read-only bench capture.");return
        path=filedialog.asksaveasfilename(defaultextension=".csv",initialfile="SERVO42C-bench.csv",filetypes=[("CSV","*.csv")])
        if not path:return
        def completed(result):
            rows,error=result
            try:
                with open(path,"w",newline="",encoding="utf-8") as handle:
                    writer=csv.writer(handle);writer.writerow(diagnostic_report.BENCH_CSV_FIELDS);writer.writerows(rows)
            except OSError as exc:
                self.message.set("Could not save bench capture: "+str(exc));return
            if error:
                self.link_uncertain=True;self.last_diagnostic_error=error
                self.connection_text.set("LINK LOST / UNKNOWN");self.refresh_workspace()
                self.message.set("Partial bench capture saved ({} samples). Link lost: {}".format(len(rows),error))
            else:self.message.set("Bench capture saved ({} host snapshots).".format(len(rows)))
        if self.submit(diagnostic_report.capture_bench,completed,internal=True):
            self.message.set("Capturing BRINGUP snapshots for 5 seconds. No motor commands sent.")

    def read_diagnostics(self, quiet=False):
        recovery=self.recovery
        def read(c):
            bench=c.read(p.GET_BENCH)
            if recovery and recovery not in ("Diagnostic firmware","Bench diagnostics only"):return bench,None,None,None,None,None,None
            def optional(op):
                try:return c.read(op)
                except DeviceRejected as exc:
                    if exc.status==3:return None
                    raise
            return bench,optional(p.GET_TIMING),optional(p.GET_STORAGE),optional(p.LUT_STATUS),optional(p.GET_CALIBRATION),optional(p.GET_ADC_STATS) if recovery=="Diagnostic firmware" else None,optional(p.GET_INHIBIT_REGS) if recovery=="Diagnostic firmware" else None
        def show(data):
            bench,timing,storage,lut,cal,stats,inhibit=data
            b=dict(zip(p.BENCH_FIELDS,bench));hz=b["core_hz"]
            board={0:"OK",1:"Clock failed",2:"Startup button held",3:"ADC conversion failed",4:"Current offset out of range",5:"Timing counter unavailable"}.get(b["board_status"],"Unknown")
            enc={0:"OK",1:"SPI timeout",2:"Parity error",3:"Weak magnetic field"}.get(b["encoder_status"],"Unknown")
            raw_ok=bool(b["flags"]&2);cal_ok=bool(b["flags"]&1)
            adc_ok=bool(b["flags"]&8)
            lines=["Board: {} | Clock: {} Hz".format(board,hz),
                   "Raw encoder: {} | Sensor: {}".format(b["raw_angle"] if raw_ok else "unavailable",enc if raw_ok or b["encoder_status"] else "No valid sample"),
                   "Calibrated angle: {} | Encoder errors: {}".format(b["cal_angle"] if cal_ok else "unavailable",b["encoder_errors"]),
                   "ADC scale: {} ({}) | ADC samples: {} | Errors: {}".format(b["scale"],"stale/invalid" if not adc_ok else "below minimum" if b["scale"]<745 else "in range",b["adc_samples"],b["adc_errors"]),
                   "ADC channels: {} / {} | Zero offsets: {} / {}".format(b["slot1"],b["slot2"],b["offset1"],b["offset2"]),
                   "STEP counter: {} | EN pin: {}".format(b["pulse"],"unknown" if b["board_status"] else "high" if b["flags"]&4 else "low"),
                   "Missed ticks: {} | UART dropped: {}".format(b["missed_ticks"],b["uart_dropped"])]
            if cal is not None:
                self.show_calibration(cal)
                if recovery=="Diagnostic firmware" and raw_ok and not cal_ok and cal[-1]!=3:
                    lines.append("Raw sensor works; correction table missing or invalid. Calibration required before normal motor operation.")
            if timing is not None:
                for i,name in enumerate(("Current loop","Position loop","Command handler")):
                    peak,overruns=timing[2*i:2*i+2]
                    lines.append("{}: {} cycles peak{} | {} observed overruns".format(name,peak," ({:.1f} us)".format(peak*1000000/hz) if hz else "",overruns))
            if storage is not None:
                lines.append("Settings: {} | Generation: {} | EN mode: {}".format("loaded" if storage[0] else "defaults",storage[2],{0:"L (low)",1:"H (high)",2:"Hold (external EN ignored)"}.get(storage[1],"unknown")))
            if lut is not None:
                lines.append("Calibration journal: {} | Upload active: {} | Written halfwords: {}".format({0:"legacy",1:"dirty",2:"verified"}.get(lut[2],"unknown"),bool(lut[1]),lut[0]))
            if recovery=="Diagnostic firmware":
                lines.append("Diagnostic image; STEP counter is a 16-bit wrapping input counter.")
                if stats is not None and stats[0]:
                    lines.append("ADC samples since boot: {} | Low scale: {} | Rails A/B: {}/{}".format(*stats[:4]))
                    lines.append("ADC min–max: scale {}–{} | A {}–{} | B {}–{}".format(*stats[4:]))
                if inhibit is not None:
                    inactive=not ((inhibit[0]|inhibit[1])&0x1000) and all((v&65535)==1200 for v in inhibit[2:6])
                    lines.append("PWM readback: "+("both gates clear, inactive compares" if inactive else "UNEXPECTED — stop testing"))
                    if not inactive:self.workspace_status.set("UNEXPECTED PWM\nSTOP TESTING")
                else:lines.append("PWM register verification unavailable.")
            elif timing is None or storage is None or lut is None:
                lines.append("Some diagnostics are unavailable in this controller state or build.")
            self.detail_text.set("\n".join(lines))
            if recovery=="Diagnostic firmware":
                findings=diagnostic_report.bench_findings(b,stats,inhibit)
                self.diagnostic_notice.set("Unexpected readings: "+ "; ".join(findings)+". Stop testing if unsafe; save a report and review the GitHub issue guide." if findings else "No monitored mismatch detected in this snapshot. This does not qualify energized operation.")
            else:self.diagnostic_notice.set("For unexpected behavior, save a report and review the GitHub issue guide.")
        self.submit(read,show,quiet=quiet,internal=bool(recovery) and not self.link_uncertain)

    def open_calibration(self):
        if self.native is not None:self.native.pages.navigate('Calibration');return
        if not self.connected:self.message.set("Connect the controller to access calibration. Initial calibration is done onboard.");return
        tabs,advanced,book,page=self.calibration_page
        tabs.select(advanced);book.select(page)
        if self.connected:self.check_calibration()

    def open_phases(self):
        if self.native is not None:self.native.pages.navigate('Phase feedback');return
        tabs,tuning,book,page=self.phase_page
        tabs.select(tuning);book.select(page)
        if self.connected:self.read_phases()

    def refresh_pid_preview(self):
        if not hasattr(self,"pid_preview") or not hasattr(self,"pid_preview_note"):return
        if getattr(self,"pid_drawing",False):return
        self.pid_drawing=True
        try:
            c=self.pid_preview;plot_lines.clear(c)
            try:values=tuple(int(v.get()) for v in self.pid_preview_vars);rows=visuals.pid_curve(values)
            except (ValueError,TypeError):
                self.pid_preview_note.set("Read gains or enter valid integer values.");return
            for slider,value in zip(self.pid_scales,values):
                if value>float(slider.cget("to")):slider.configure(to=value)
                # ttk.Scale.set invokes command; suppress it during entry synchronization.
                if abs(slider.get()-value)>.5:
                    cmd=slider.cget("command");slider.configure(command="")
                    slider.set(value);slider.configure(command=cmd)
            w=max(200,c.winfo_width());h=max(100,c.winfo_height())
            left=48;right=w-14;top=22;bottom=h-25;mid=(top+bottom)/2
            live=self.settings_review.current.get('PID') if self.pid_compare.get() else None
            prev=self.settings_review.previous.get('PID') if self.pid_compare.get() else None
            overlays=[(visuals.pid_curve(v),color,dash) for v,color,dash in ((live,'#e2e8ef',(5,3)),(prev,'#94a3b8',(2,4))) if v is not None and tuple(v)!=values]
            peak=max([values[4],max(abs(v) for row in rows for v in row[1:]),1]+[max(abs(row[-1]) for row in series) for series,_,_ in overlays])
            c.create_line(left,mid,right,mid,fill="#536477")
            c.create_text(left-4,top,anchor="e",text=str(round(peak)),fill="#bac6d4")
            c.create_text(left-4,bottom,anchor="e",text=str(-round(peak)),fill="#bac6d4")
            strokes=plot_lines.Strokes(c)
            for n,(name,color) in enumerate((("P","#60a5fa"),("I","#fbbf24"),("D","#c084fc"),("Output","#34d399")),1):
                points=[coord for row in rows for coord in (left+(right-left)*row[0]/200,mid-(bottom-top)*row[n]/(2*peak))]
                strokes.line(points,color)
                c.create_text(left+(n-1)*65,8,anchor="w",text=name,fill=color)
            for series,color,dash in overlays:
                points=[coord for row in series for coord in (left+(right-left)*row[0]/200,mid-(bottom-top)*row[-1]/(2*peak))]
                strokes.line(points,color,dash=dash)
            strokes.paint()
            c.create_text(left,bottom+10,anchor="w",text="0 ms",fill="#bac6d4")
            c.create_text(right,bottom+10,anchor="e",text="200 ms",fill="#bac6d4")
            self.pid_preview_note.set("Calculated P/I/D contributions and limited output for a fixed example error trace. Not a motor response prediction. White dashed: last readback; gray dotted: previous readback (when different). Kp {:.3f} | Ki {:.3f} | Kd {:.3f}.".format(*(v/4096 for v in values[:3])))
        finally:self.pid_drawing=False

    def read_phases(self,quiet=False):
        if not self.connected or self.link_uncertain or self.cal_active or self.lut_active:return
        diagnostic=bool(self.recovery)
        def read(c):
            b=c.read(p.GET_BENCH)
            return b,None if diagnostic else (c.status(),c.run_status())
        def show(result):
            raw,monitor=result
            if monitor:self.update_monitor(monitor)
            b,ab=visuals.phase_feedback(raw)
            if b["adc_samples"]==self.phase_last:ab=None
            self.phase_last=b["adc_samples"];self.phase_sample=(b,ab)
            self.phase_history.append(ab)
            self.draw_phases()
        self.submit(read,show,quiet=quiet,internal=self.recovery in ("Diagnostic firmware","Bench diagnostics only"))

    def draw_phases(self):
        c=self.phase_canvas;plot_lines.clear(c)
        w=max(250,c.winfo_width());h=max(150,c.winfo_height())
        left=45;right=max(left+50,int(w*.62));top=25;bottom=h-25;mid=(top+bottom)/2
        rows=list(self.phase_history)
        peak=max([16]+[abs(v) for row in rows if row is not None for v in row])
        c.create_line(left,mid,right,mid,fill="#536477")
        c.create_text(left-4,top,text=str(peak),anchor="e",fill="#bac6d4")
        c.create_text(left-4,bottom,text=str(-peak),anchor="e",fill="#bac6d4")
        strokes=plot_lines.Strokes(c)
        for n,color in enumerate(("#60a5fa","#fbbf24")):
            points=[]
            for i,row in enumerate(rows):
                if row is None:
                    strokes.line(points,color)
                    points=[]
                    continue
                points.extend((left+(right-left)*i/max(1,len(rows)-1),mid-(bottom-top)*row[n]/(2*peak)))
            strokes.line(points,color)
            c.create_text(left+n*75,10,text="Phase "+("A" if n==0 else "B"),anchor="w",fill=color)
        cx=(right+w)/2;cy=mid;radius=max(15,min((w-right)/2-12,(bottom-top)/2-6))
        strokes.ring(cx,cy,radius,"#536477")
        c.create_line(cx-radius,cy,cx+radius,cy,fill="#60a5fa")
        c.create_line(cx,cy-radius,cx,cy+radius,fill="#fbbf24")
        if self.phase_sample:
            b,ab=self.phase_sample
            if ab is None:self.phase_note.set("ADC stale or invalid — no live current vector. Samples: {}. Encoder raw: {}.".format(b["adc_samples"],b["raw_angle"]))
            else:
                a,z=ab;scale=max(peak,(a*a+z*z)**.5,1)
                strokes.arrow(cx,cy,cx+radius*a/scale,cy-radius*z/scale,"#34d399")
                self.phase_note.set("Phase A: {:+d} | Phase B: {:+d} raw counts | ADC samples: {}".format(a,z,b["adc_samples"]))
        else:self.phase_note.set("No phase feedback yet.")
        strokes.paint()
        c.create_text(cx,bottom+12,text="Current vector",fill="#bac6d4")

    def refresh_cal_start(self):
        if not hasattr(self,"cal_start_button"):return
        allowed=self.connected and not self.link_uncertain and not self.recovery and not self.cal_active and not self.lut_active
        self.cal_start_button.configure(state="normal" if allowed else "disabled")

    def reset_readiness(self,message="Checking controller readiness…"):
        self.cal_checks=None;self.cal_ready_limit=None
        self.cal_ready_summary.set(message);self.cal_ready_text.set(message)
        self.refresh_cal_start()
        self.cal_tree.delete(*self.cal_tree.get_children())
        self.cal_current_note.set("Counts are not amps. Current limit unknown until connected.")

    def use_motor_current_for_calibration(self):
        def done(drive):
            self.observe_settings("Drive",drive)
            self.cal_current.set(str(drive[2]))
            self.message.set("Calibration current set to configured command {}. No motion or write sent; confirm motor rating before Start.".format(drive[2]))
        self.submit(lambda c:c.read(p.GET_DRIVE),done)

    def update_cal_current(self):
        if not hasattr(self,"cal_start_button"):return
        try:current=int(self.cal_current.get())
        except ValueError:current=0
        limit=self.cal_ready_limit
        if limit is None:
            self.refresh_cal_start();return
        self.cal_current_note.set("{} / {} configured counts ({:.0f}% of limit, not amperes). Tolerance is raw encoder counts.".format(current,limit,100*current/max(1,limit)))
        if self.cal_checks is not None:
            checks=[(name,0<current<=limit if name=="Current request" else ok,why) for name,ok,why in self.cal_checks]
            self.render_cal_checks(checks)

    def render_cal_checks(self,checks):
        self.cal_checks=checks
        self.cal_ready_text.set(visuals.checks_text(checks))
        blocked=[(name,ok,why) for name,ok,why in checks if not ok]
        actionable=commissioning.sweep_checks(checks,self.snapshot[1]) if self.snapshot else checks
        remaining=[name for name,ok,_ in actionable if not ok]
        self.cal_ready_summary.set("Ready for unloaded sweep" if not remaining else "Next: "+", ".join(remaining))
        self.refresh_cal_start()
        self.cal_tree.delete(*self.cal_tree.get_children())
        for name,ok,why in sorted(checks,key=lambda v:v[1]):
            managed=not ok and name=="External enable" and bool(self.snapshot and self.snapshot[1]["flags"]&p.RUN_SOFTWARE_HOLD)
            self.cal_tree.insert("","end",values=(name,"OK" if ok else "AUTO" if managed else "BLOCKED","—" if ok else why),tags=("ok" if ok or managed else "blocked",))

    def check_calibration(self,quiet=False):
        if not self.connected or self.link_uncertain or self.recovery:
            self.reset_readiness("Connect to motor firmware to check readiness.")
            return
        try:current=int(self.cal_current.get())
        except ValueError:current=0
        def read(c):
            checks,limit=visuals.calibration_checks(c,current)
            return checks,limit,(c.status(),c.run_status())
        def show(result):
            checks,limit,monitor=result
            self.update_monitor(monitor)
            self.cal_ready_limit=limit
            self.cal_checks=checks
            self.update_cal_current()
        self.submit(read,show,quiet=quiet)

    def start_calibration(self):
        if not self.connected or self.link_uncertain or self.recovery or self.cal_active or self.lut_active or self.pending is not None or self.future is not None and not self.quiet:
            self.message.set("Connect and wait for the current operation.");return
        try:
            current=int(self.cal_current.get()); sweep=Sweep(int(self.cal_hysteresis.get()))
            if not 1<=current<=(3000 if self.device_version and self.device_version[:3]>=(0,1,13) else 2047): raise ValueError("Enter a positive calibration current within the configured limit.")
            # The worker rechecks the live limit; never block Start on a cached limit.
        except ValueError as exc:
            self.message.set(str(exc));return
        if not messagebox.askyesno("Calibration motion","Studio first verifies settings can be saved with output off. Only then will it attempt a full turn forward and back at current command {} (not calibrated mA). Confirm the motor is uncoupled, limits disabled, current appropriate, and an independent hardware stop is available. EN Hold ignores external EN. Prior powered ADC saturation remains unresolved; use original same-board backup recovery where available.".format(current)):
            return
        self.cal_sweep=sweep;self.cal_sweep_drive=None
        self.draw_sweep_graph()
        self.cancel_calibration.clear()
        self.cal_active=True;self.cal_need_step=False
        self.cal_start_button.configure(state="disabled");self.cal_program_button.configure(state="disabled");self.sweep_progress["value"]=0
        self.cal_text.set("Checking readiness and verifying settings storage with output off.")
        def begin(c):
            # A rejected save is a commissioning failure, not a failed
            # powered sweep. Leave the actual flash failure visible.
            return commissioning.begin_sweep(c,current,self.cancel_calibration.is_set,verify_storage=True)
        def started(result):
            checks,limit,active,drive=result
            # A concurrent urgent stop always wins over a delayed acknowledgement.
            if not self.cal_active:return
            self.cal_active=active;self.cal_sweep_drive=drive
            self.next_poll=0
            self.refresh_mode_controls()
            self.cal_ready_limit=limit;self.render_cal_checks(checks)
            self.cal_text.set("Checking full-rate feedback with output off, then starting sweep. Keep clear of the shaft." if active else "Sweep not started: "+", ".join(name for name,ok,_ in checks if not ok)+". Output remains off.")
        if not self.submit(begin,started,internal=True):
            self.cal_active=False
            self.reset_readiness()

    def calibration_sample(self,status):
        if not self.cal_active: return
        if status[2]==p.CAL_ABORTED:
            self.cal_active=False;self.cal_need_step=False
            self.reset_readiness("Calibration aborted by controller.")
            self.cal_text.set("Calibration aborted at knot {}. Reading actual fault and first-failure registers.".format(status[0]))
            def inspect(c):
                return c.status(),c.run_status(),c.read(p.GET_FAILURE)
            def show(data):
                s,r,f=data
                self.update_monitor((s,r))
                error="Calibration aborted: fault {}, pending {}, first failure reason {}, tick {}. No automatic retry.".format(s["faults"],r["pending_fault"],f[0],f[1])
                self.cal_text.set(error);self.message.set(error);self.last_diagnostic_error=error
            self.submit(inspect,show,internal=True)
            return
        self.cal_need_step=self.cal_sweep.accept(status)
        self.sweep_progress["value"]=status[0]
        self.draw_sweep_graph()
        if self.cal_sweep.lut is not None:
            self.cal_active=False;self.cal_program_button.configure(state="normal")
            self.cal_text.set("Sweep complete; output disabled. Disagreement: {} raw counts. Settings storage verified. Click Save & program calibration to write the new table.".format(self.cal_sweep.peak))
        else:
            self.cal_text.set("Calibration knot {} / 400. Output may be energized; use independent hardware stop if necessary.".format(status[0]))

    def draw_sweep_graph(self):
        c=getattr(self,"sweep_canvas",None)
        if c is None or not c.winfo_exists():return
        plot_lines.clear(c)
        samples=getattr(self.cal_sweep,"samples",[]) if self.cal_sweep else []
        forward,reverse=visuals.sweep_curves(samples)
        if not forward:
            self.sweep_graph_note.set("No measured sweep samples for this connection.")
            return
        w=max(220,c.winfo_width());h=max(100,c.winfo_height())
        left,right,top,bottom=50,w-18,18,h-28
        lo=min([0]+[y for _,y in forward+reverse]);hi=max([360]+[y for _,y in forward+reverse])
        def xy(x,y):return left+(right-left)*x/360,bottom-(bottom-top)*(y-lo)/(hi-lo)
        for v in (0,90,180,270,360):
            x,_=xy(v,lo);c.create_line(x,top,x,bottom,fill="#303844")
            c.create_text(x,bottom+12,text=str(v)+"°",fill="#bac6d4")
            _,y=xy(0,v);c.create_line(left,y,right,y,fill="#303844")
            c.create_text(left-4,y,anchor="e",text=str(v)+"°",fill="#bac6d4")
        strokes=plot_lines.Strokes(c)
        strokes.line((*xy(0,0),*xy(360,360)),"#94a3b8",width=1,dash=(5,4))
        for series,color in ((forward,"#60a5fa"),(reverse,"#f2b36f")):
            if len(series)>1:strokes.line((q for pt in series for q in xy(*pt)),color)
            elif series:
                x,y=xy(*series[0]);c.create_oval(x-3,y-3,x+3,y+3,fill=color,outline="")
        strokes.paint()
        self.sweep_graph_note.set("Blue forward · orange reverse · dashed ideal | {} / 401 samples. {}".format(len(samples),"Sweep result validated by host table checks." if getattr(self.cal_sweep,"lut",None) is not None else "Sweep incomplete; do not interpret as a valid LUT."))

    def stop_calibration(self):
        self.cancel_calibration.set()
        self.cal_active=False;self.cal_need_step=False
        self.reset_readiness("Stop requested — refresh readiness after confirmation.")
        self.submit(lambda c:c.write(p.CAL_STOP),urgent=True)
        self.cal_text.set("Stop requested. Confirm output is disabled before handling the motor.")

    def export_calibration(self):
        if self.cal_sweep is None or self.cal_sweep.lut is None:
            self.message.set("Complete a valid sweep first.");return
        path=filedialog.asksaveasfilename(defaultextension=".bin",filetypes=[("Raw LUT binary","*.bin")])
        if path:
            try:
                with open(path,"wb") as f:f.write(self.cal_sweep.lut)
            except OSError as exc:self.message.set(str(exc));return
            self.message.set("Calibration LUT exported. Not programmed to the controller.")

    def import_factory_calibration(self):
        if not self.connected or self.link_uncertain or self.recovery or self.cal_active or self.lut_active or self.pending is not None or self.future is not None and not self.quiet:
            self.message.set("Connect and finish the current operation first.");return
        path=filedialog.askopenfilename(title="Select original same-board factory backup",filetypes=[("Full flash backup","*.hex *.bin"),("All files","*")])
        if not path:return
        try:table=load_factory_calibration(path)
        except (OSError,ValueError) as exc:
            messagebox.showerror("Backup rejected",str(exc));return
        if not messagebox.askyesno("Confirm same motor and encoder","Import only the calibration from an original, known-good factory backup of this exact board and motor, with the same encoder magnet alignment. Do not use another controller's dump. Geometry: {}. No motion or flash writes will occur until you explicitly select Save & program calibration. Continue?".format(table.geometry)):
            return
        def check(c):
            status,run=c.status(),c.run_status()
            if status["state"]==2 or run["flags"]&17:raise ValueError("Disable motor output and finish teaching before importing.")
            drive=tuple(c.read(p.GET_DRIVE))
            if drive[5]!=table.geometry:raise ValueError("Backup geometry {} does not match current drive geometry {}. Correct motor setup before importing.".format(table.geometry,drive[5]))
            return drive
        def loaded(drive):
            self.cal_sweep=table;self.cal_sweep_drive=drive
            self.draw_sweep_graph()
            self.sweep_progress["value"]=400
            self.cal_program_button.configure(state="normal")
            self.cal_text.set("Factory calibration loaded locally (CRC32 {}). Click Save & program calibration. No motor movement or flash write has occurred.".format(table.crc))
        self.submit(check,loaded)

    def start_lut(self):
        if not self.connected or self.link_uncertain or self.recovery or self.cal_active or self.lut_active or self.pending is not None or self.future is not None and not self.quiet:
            self.message.set("Connect and wait for the current operation.");return
        if self.cal_sweep is None or self.cal_sweep.lut is None:
            self.message.set("Complete a valid sweep or import a verified same-motor factory backup first.");return
        if not messagebox.askyesno("Replace calibration LUT","This replaces the board-specific lookup table. Keep a full original flash backup and recovery programmer. Studio will inhibit EN, save the active motor configuration, and then program the calibration. Keep the motor uncoupled and do not remove power. Restore the original backup before returning to factory or older firmware. Continue?"):
            return
        expected_drive=self.cal_sweep_drive
        def preflight(c):
            try:return commissioning.prepare_lut(c,expected_drive,self.cancel_calibration.is_set),None
            except ValueError as exc:return None,str(exc)
        def ready(result):
            generation,error=result
            if error:
                self.cal_text.set("Not programmed: "+error);self.message.set(error);return
            # The transfer independently rechecks EN and storage before its first write.
            if self.cancel_calibration.is_set() or not self.connected or self.link_uncertain:return
            self.lut_transfer=LutTransfer(self.cal_sweep.lut);self.lut_active=True
            self.cal_start_button.configure(state="disabled");self.cal_program_button.configure(state="disabled")
            self.lut_progress["value"]=0
            self.cal_text.set("Settings saved (generation {}). Programming calibration; keep power on.".format(generation))
        self.cancel_calibration.clear()
        self.submit(preflight,ready)

    def lut_advance(self,result):
        if not self.lut_active:return
        count,done=result;self.lut_progress["value"]=count
        if done:
            self.lut_active=False
            self.cal_text.set("Settings and calibration programmed and verified. Inspect the table and confirm mechanical reference before enabling. Older builds require a power cycle.")
        else:
            self.cal_text.set("Programming LUT: {} / 32768 bytes acknowledged. Keep power on and EN inactive.".format(count))

    def abort_lut(self):
        self.lut_active=False
        self.cal_program_button.configure(state="disabled")
        def aborted(_):
            if self.cal_sweep is not None and self.cal_sweep.lut is not None and not self.link_uncertain and not self.recovery:
                self.cal_program_button.configure(state="normal")
            self.cal_text.set("Abort acknowledged. A partial table remains invalid. Save & program calibration restarts from the beginning.")
        self.submit(lambda c:c.write(p.LUT_ABORT),aborted,urgent=True)
        self.cal_text.set("Abort requested. Verify the controller before restarting.")

    def show_calibration(self, data):
        winding, jump, forward, reverse, flat, flags = data
        self.calibration_text.set("Structural check: {}\nWinding: {} counts\nLargest adjacent change: {} counts\nForward: {}  Reverse: {}  Flat: {}\nMarkers: {}  Half-turn ambiguity: {}\nRead-only check; does not establish physical calibration accuracy.".format("passed" if flags == 3 else "failed",winding,jump,forward,reverse,flat,"valid" if flags&1 else "invalid","yes" if flags&4 else "no"))

    def start_trial(self):
        if not self.connected or self.link_uncertain or self.recovery or self.cal_active or self.lut_active or self.pending is not None or self.future is not None and not self.quiet:
            self.message.set("Connect and wait for the current transaction."); return
        if self.trial_pending is not None:
            self.message.set("Retrieve or clear the previous trial first."); return
        try:
            args=tuple(int(v.get()) for v in (self.trial_end,self.trial_count,self.trial_interval,self.trial_tolerance,self.trial_tail))
        except ValueError:
            self.message.set("Enter integer trial settings, including a deliberate endpoint."); return
        if not messagebox.askyesno("Test move","Command one position move to {} counts with the currently applied gains? Verify clearance and the independent hardware stop.".format(args[0])):
            return
        watch=self.auto_retrieve.get()
        baseline=self.trials[0] if self.trials else None
        expected=self.search_candidate if baseline is not None else None
        def started(capture):
            self.trial_pending=capture;self.trial_monitor=watch
            self.trial_text.set("Test move accepted. Wait for trace completion, then disable output. "+("Studio will retrieve automatically." if watch else "Retrieve the trace manually."))
        # Each trial owns a separate cancellation token; a subsequent trial
        # cannot clear a cancellation requested for an older in-flight trial.
        token=Event();self.cancel_trial=token
        self.submit(lambda c:begin_trial(c,*args,cancelled=token.is_set,baseline=baseline,expected_gains=expected),started)

    def trial_progress(self,capture,result):
        progress,status,run=result
        self.update_monitor((status,run))
        if capture is not self.trial_pending or not self.trial_monitor:return
        recorded,stage,trial=progress
        if stage=="complete":
            self.trial_monitor=False;self.accept_trial(capture,trial)
        elif stage=="disable":
            self.trial_text.set("Recording complete. Disable output when mechanically safe; Studio will retrieve automatically.")
        else:
            self.trial_text.set("Recording {} / {} samples. Motor may be moving.".format(recorded,capture.count))

    def accept_trial(self,capture,trial):
        if capture is not self.trial_pending:return
        try:
            rank_trials(self.trials+[trial],self.trial_profile.get())
        except ValueError as exc:
            self.trial_text.set(str(exc)+". Clear comparisons to start a new group.");return
        self.trials.append(trial);self.trial_pending=None;self.trial_monitor=False
        if self.search_candidate == trial.gains:self.search_candidate=None
        self.show_trials()

    def retrieve_trial(self):
        capture=self.trial_pending
        if capture is None:
            self.message.set("Record a test move first."); return
        if self.submit(lambda c:finish_trial(c,capture),lambda trial:self.accept_trial(capture,trial)):
            self.trial_monitor=False

    def show_trials(self):
        if not self.trials:
            self.trial_text.set("No eligible trials recorded."); return
        ranking=rank_trials(self.trials,self.trial_profile.get())
        lines=["{} eligible trial(s) · {} objective".format(len(self.trials),self.trial_profile.get())]
        for i,(score,gains,count) in enumerate(ranking[:6]):
            lines.append("{}: Kp={} Ki={} Kd={} · score {:.3f} · {} run(s)".format(i+1,*gains[:3],score,count))
        lines.append("Lower score is better. Compare only trials on the same mechanism and load. Recommendation is not a stability guarantee.")
        self.trial_text.set("\n".join(lines))

    def copy_best_gains(self):
        if len({t.gains for t in self.trials})<2:
            self.message.set("Record at least two distinct gain configurations first."); return
        _,gains,_=rank_trials(self.trials,self.trial_profile.get())[0]
        self.fill(self.config_vars[1],gains)
        self.message.set("Best measured gains copied to PID editor only. Review before applying.")

    def clear_trials(self):
        if messagebox.askyesno("Clear comparisons","Clear recorded comparisons and the pending trial reference? This does not stop the motor or recording."):
            self.trials.clear();self.trial_pending=None;self.trial_monitor=False;self.show_trials();self.reset_search()

    def reset_search(self):
        self.search_candidate=None;self.search_rejected.clear()
        self.search_text.set("Record comparable trials, enter reviewed gain bounds, then request the next candidate. No gains are applied automatically.")

    def next_gains(self):
        if self.trial_pending is not None:
            self.message.set("Retrieve or clear the pending trial before requesting another candidate.");return
        try:
            caps=tuple(int(v.strip()) for v in self.search_caps.get().split(","))
            proposal=suggest(self.trials,self.trial_profile.get(),caps,int(self.search_step.get()),self.search_rejected,int(self.search_repeats.get()))
        except ValueError as exc:
            self.search_text.set(str(exc));return
        self.search_candidate=proposal.candidate
        if proposal.candidate is None:
            self.search_text.set("No untested neighbors remain within the chosen bounds and integer resolution. Best measured Kp/Ki/Kd: {}. This is a local search result, not proof of stability.".format(proposal.best[:3]));return
        self.fill(self.config_vars[1],proposal.candidate)
        self.search_text.set("Best measured: {}\nNext candidate (may repeat a gain set): {}\nSearch steps: {}\nSkipped: {}\nCandidate copied to PID editor only. Review and apply while disabled, return to the same starting point, then record and retrieve another trial. If the candidate fails, disable output and skip it before continuing.".format(proposal.best[:3],proposal.candidate[:3],proposal.steps,len(self.search_rejected)))

    def apply_suggested(self):
        candidate=self.search_candidate
        if candidate is None or not self.trials or self.trial_pending is not None:
            self.message.set("Suggest a candidate and finish any pending trial first.");return
        baseline=self.trials[0]
        if not messagebox.askyesno("Apply trial gains","Apply Kp/Ki/Kd {} to RAM only? Disable external EN and output first. No arm, save or motion command will be sent.".format(candidate[:3])):return
        def applied(gains):
            self.fill(self.config_vars[1],gains)
            self.search_text.set("Candidate {} applied and read back. Return to the same starting point, arm manually and record a trial.".format(gains[:3]))
        def apply(c):
            commissioning.prepare(c)
            return apply_trial_gains(c,candidate,baseline)
        self.submit(apply,applied)

    def skip_gains(self):
        if self.search_candidate is None:
            self.message.set("No proposed candidate to skip.");return
        self.search_rejected.add(self.search_candidate);self.search_candidate=None
        self.search_text.set("Candidate excluded from further suggestions. If a trial is pending, retrieve or clear it first. Skipping does not send motor commands.")

    def show_trace_status(self,data):
        count,requested,interval,flags=data
        self.trace_text.set("{} / {} samples at {} ms · {}{}".format(count,requested,interval,"recording" if flags&1 else "stopped"," · faulted" if flags&2 else ""))

    def get_trace(self):
        try: tolerance=int(self.trace_tolerance.get())
        except ValueError:
            self.message.set("Enter a valid settling tolerance."); return
        if tolerance<1:
            self.message.set("Tolerance must be positive."); return
        def retrieve(c):
            if c.run_status()["flags"]&1:
                raise ValueError("Disable motor output before downloading a trace")
            return c.read_trace()
        def display(data):
            rows,interval,faulted=data; self.trace_rows=rows
            try:
                result=analyze(rows,interval,faulted,tolerance)
                self.trace_text.set("\n".join("{}: {}".format(k.replace("_"," "),round(v,2) if isinstance(v,float) else v if v is not None else "not settled") for k,v in result.items()))
            except ValueError as exc: self.trace_text.set(str(exc)+". Raw trace can still be exported.")
        self.submit(retrieve,display)

    def export_trace(self):
        if not self.trace_rows:
            self.message.set("Retrieve a trace first."); return
        path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                with open(path,"w",newline="",encoding="utf-8") as f:
                    writer=csv.writer(f);writer.writerow(("tick_ms","actual","target","demand","load_permille"));writer.writerows(self.trace_rows)
            except OSError as exc: self.message.set(str(exc))

    def toggle_graph(self):
        if self.native is not None:self.native.freeze();return
        self.frozen_history=list(self.history) if self.graph_paused.get() else []
        self.draw_graph()

    def clear_history(self):
        if self.native is not None:self.native.clear();return
        self.history.clear();self.frozen_history=[];self.graph_paused.set(False)
        self.draw_graph()

    def draw_graph(self):
        if self.native is not None:self.native.graph();return
        canvas=self.graph;plot_lines.clear(canvas)
        if not self.connected:
            self.graph_caption.set("Live graphs appear after connection.")
            canvas.create_text(12,12,text="Connect the controller to start recording.",fill="#b4c0ce",anchor="nw");return
        view=self.graph_view.get()
        if view not in preferences.VIEWS:view="Position"
        seconds=int(self.graph_range.get().split()[0])
        history=self.frozen_history if self.graph_paused.get() else self.history
        rows,series=preferences.graph_series(history,seconds,view)
        unit={"Position":"counts","Error":"counts","Speed":"counts/s","Load":"%"}[view]
        duration=rows[-1][0]-rows[0][0] if len(rows)>1 else 0
        cadence=" · {:.1f} host samples/s".format((len(rows)-1)/duration) if duration>0 else ""
        self.graph_caption.set(view+" · "+unit+" · "+self.graph_range.get()+" · "+(", ".join(name for _,name,_ in series))+cadence+(" · frozen" if self.graph_paused.get() else "")+(" · stale" if not self.connected or self.link_uncertain or self.snapshot is None else ""))
        if len(rows)<2:
            canvas.create_text(12,12,text="Waiting for telemetry samples",fill="#b4c0ce",anchor="nw");return
        left,top=84,18;w=max(canvas.winfo_width()-left-18,1);h=max(canvas.winfo_height()-top-32,1)
        lo=min(r[col] for r in rows for col,_,_ in series);hi=max(r[col] for r in rows for col,_,_ in series)
        if hi==lo:lo-=1;hi+=1
        for i in range(5):
            y=top+h*i/4;value=hi-(hi-lo)*i/4
            canvas.create_line(left,y,left+w,y,fill="#303844")
            canvas.create_text(left-6,y,text="{:.5g}".format(value),fill="#b4c0ce",anchor="e")
            x=left+w*i/4
            canvas.create_text(x,top+h+10,text="{:g}s".format(-seconds+seconds*i/4),fill="#b4c0ce",anchor="n")
        end=rows[-1][0];start=end-seconds
        strokes=plot_lines.Strokes(canvas)
        for col,name,color in series:
            points=[v for r in rows for v in (left+w*(r[0]-start)/seconds,top+h*(hi-r[col])/(hi-lo))]
            strokes.line(points,color)
        strokes.paint()

    def export_csv(self):
        if self.native is not None:self.native.export();return
        path = filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                with open(path,"w",newline="",encoding="utf-8") as f:
                    writer=csv.writer(f);writer.writerow(("elapsed_s","actual","target","speed_counts_s","load_permille"));writer.writerows(self.history)
            except OSError as exc: self.message.set(str(exc))

    def save_ui_preferences(self):
        prefs=dict(self.ui_preferences)
        prefs.update(port="",baud=self.native_baud.get(),address=self.native_address.get(),
            graph_range=self.graph_range.get(),graph_view=self.graph_view.get(),graph_scale=self.graph_scale.get(),
            display_unit=self.display_unit.get(),travel_per_rev=self.travel_per_rev.get(),
            window_width=self.root.winfo_width(),window_height=self.root.winfo_height(),increment=self.step_increment.get())
        if self.native is not None:
            prefs.update(curve=self.native.pages.curve.get(),ramp=self.native.pages.ramp.get())
            opt=self.native.pages.graph_options["Current vector"]
            prefs.update(vector_range=opt["range"].get(),vector_scale=opt["vector_scale"].get(),vector_radius=opt["radius"].get(),vector_trail=opt["trail"].get(),vector_rings=opt["rings"].get())
        self.ui_preferences=preferences.validate(prefs)
        preferences.save(self.preferences_path,self.ui_preferences)
    def close(self):
        if self.native is not None:self.native.disconnect(exit_app=True);return
        if self.factory_window is not None:
            if not messagebox.askyesno("Exit","Closing Factory core does not stop motor motion. Continue?"):return
            if not self.factory_window.factory_close():return
        self.cancel_dashboard_press()
        if self.connected and not messagebox.askyesno("Exit", "Exiting does not stop ordinary motor motion. Continue?"):
            return
        if self.cal_active:self.stop_calibration()
        if self.lut_active:self.abort_lut()
        try:
            self.save_ui_preferences()
        except OSError as exc:
            messagebox.showwarning("Preferences",str(exc))
        self.cancel_trial.set()
        self.reopen_pending=False;self.disconnect_pending=False
        self.closing = True


def main():
    root=tk.Tk()
    windows=ControllerWindows(root,Studio,preferences.path())
    windows.open()
    root.mainloop()
    root.destroy()


if __name__ == "__main__":
    main()
