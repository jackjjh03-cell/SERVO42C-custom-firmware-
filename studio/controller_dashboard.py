"""Native SERVO42C dashboard. Serial work stays off the Tk thread."""
import csv
import json
from pathlib import Path
import time
import traceback
import math
import sys
from collections import deque
from tkinter import filedialog, messagebox, ttk
import tkinter as tk
from studio.core.factory_studio import FactoryClient, FIELDS, SharedUARTFirmwareError, show, signed_delta48
from .absolute_motion import AbsoluteMoveResult, execute_absolute_move, uart_hold_state, uart_waiting_for_en
from . import units, native_graph, current_vector, theme
from .diagnostics import native_error_lines, native_readback_time
from .controller_pages import NativePages
from decimal import Decimal
from threading import Event
from .native_timing import TimingObservation
from queue import SimpleQueue, Empty
from typing import NamedTuple
from . import controller_native as native
from .position_follow import PositionFollow
from .shared_uart import SharedUARTBusy, LEASE, NORMAL, STOP

def package_build_info(path=None):
    """Identify the local matched package, not the controller's flashed image."""
    if path is None:
        path=Path(__file__).resolve().parent.parent/"firmware"/"BUILD.json"
    try:
        doc=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc,dict):return "not available"
        if doc.get("local_build") is True:
            value=doc.get("application_sha256")
            if isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value):
                return "local candidate SHA-256 "+value
        value=doc.get("integration_commit")
        if isinstance(value,str) and len(value)==40 and all(c in "0123456789abcdef" for c in value):
            return value
    except (OSError,ValueError,TypeError):
        pass
    return "not available"
# Missing optional telemetry is not evidence that the controller is offline.
OPTIONAL_FIELDS = (1,2,4,8,9,10,12,13,14,15,16,17,18,20,21,22,23,27,28,29,30,32,33,38,40,41,42,43,44)
LIVE_FIELDS = (0,3,4,5,6,7,11,13,19,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,42,43,44)
FLAG_FIELDS = (5,7,24,26,31,35)
ENCODER_FIELDS=(34,35,36,37)
# Diagnostic-only readouts, never used for motion admission or plotted traces.
SLOW_MONITOR_FIELDS=(4,13,29,33,38)
# MON1 packs existing scalar diagnostic values without changing frame length.
# Group cache is local to one acquisition; state/drive/reference rechecks
# invalidate the relevant groups before reading again.
MONITOR_GROUPS=((0,5,6,7),(24,25,26,31),(34,35,36,37),
                (0xfc,0xfb,0xf2,0xf3),(39,0xf1,0xf6,9),
                (3,11),(4,13),(42,43))
MONITOR_FIELDS={selector:(0xd0+group,width*i,width)
                for group,fields in enumerate(MONITOR_GROUPS)
                for width in (8 if group<5 else 16,)
                for i,selector in enumerate(fields)}

# Native position-loop CONTROL_OUTPUT is clamped to +/-8000 in
# motion_timer_irq. This is not PWM duty, measured phase current or torque.
PID_DEMAND_LIMIT=8000

def drive_demand_display(result):
    """Percentage of the native PID ceiling, with signed raw readback."""
    if not result or result.get("cal_busy"):
        return "—","PID max 8,000 raw"
    d=result.get("data",{})
    if d.get(0)==0:return "—","Not used in OPEN"
    if d.get(0) not in (1,2):return "—","Mode unknown"
    if d.get(24)==0 or result.get("inhibit")==1:return "—","Output disabled"
    ext=result.get("extension")
    if d.get(24)!=1 or (ext is not None and ext.get("gates")!=3):
        return "—","Output unconfirmed"
    value=d.get(32)
    if type(value) is not int or not -(1<<31)<=value<1<<32:return "—","Demand unavailable"
    value=signed32(value) if value>=0 else value
    if abs(value)>PID_DEMAND_LIMIT:return "—","Demand out of range"
    return "{:.1f}%".format(100*abs(value)/PID_DEMAND_LIMIT),"{:,} / {:,} raw".format(value,PID_DEMAND_LIMIT)

def monitor_gap(baud,elapsed,leased=False):
    """Bound background acquisition duty without extending leased-motion gaps."""
    minimum=.035 if baud>=57600 else .1
    return minimum if leased else max(minimum,min(.15,max(0.,elapsed)*.25))
# Motion-critical flags must be present before validation in every snapshot.
assert set(FLAG_FIELDS).issubset(LIVE_FIELDS) and not set(FLAG_FIELDS).intersection(OPTIONAL_FIELDS)
MODE_LABELS = ("OPEN","FOC","UART")
MOTION_LABELS = ("Increment","Velocity (continuous rotation)","Hold-to-jog","Torque (experimental)","Absolute")
NATIVE_BAUDS=tuple(str(x) for x in (9600,19200,25000,38400,57600,115200))
NATIVE_ADDRESSES=tuple("{:02X}".format(x) for x in range(0xe0,0xea))


# Keep the controller's 3 ms receive-turnaround guard. Windows 7's
# default timer granularity can stretch every short sleep to ~15.6 ms.
# Request a finer timer only while a Studio serial session is open.
def request_serial_timer():
    if sys.platform!="win32":return None
    try:
        import ctypes
        winmm=ctypes.WinDLL("winmm")
        if winmm.timeBeginPeriod(1)==0:
            return lambda:winmm.timeEndPeriod(1)
    except (OSError,AttributeError):pass
    return None

def close_controller(client):
    release=getattr(client,"serial_timer_release",None)
    try:client.port.close()
    finally:
        if release is not None:
            client.serial_timer_release=None
            release()

def open_serial_port(device,baud,timeout,write_timeout):
    import serial
    port=serial.Serial(port=None,baudrate=baud,timeout=timeout,write_timeout=write_timeout)
    try:
        port.dtr=False;port.rts=False;port.port=device;port.open()
        return port
    except Exception:
        port.close()
        raise


def open_controller(device,baud=115200,address=0xe0):
    if baud not in (9600,19200,25000,38400,57600,115200) or address not in range(0xe0,0xea):
        raise ValueError("Unsupported factory UART settings")
    client=FactoryClient(open_serial_port(device,baud,.5,.5),address=address,echo=None)
    client.serial_timer_release=request_serial_timer()
    return client


def open_shared_controller(endpoint):
    endpoint.connect()
    client=FactoryClient(endpoint,address=endpoint.address,echo=None,shared_endpoint=endpoint)
    client.serial_timer_release=request_serial_timer()
    try:
        # A reset or USB reconnect must pass the same read-only check again.
        # Retry a missing or incomplete read, never a valid unsupported reply.
        for attempt in range(3):
            try:
                client.verify_shared_adapter()
                return client
            except SharedUARTFirmwareError:
                raise
            except IOError:
                if attempt==2:raise
                endpoint.connect()
    except Exception:
        close_controller(client)
        raise


def bus_maintenance(kind,live):
    return (kind in ("Mode","Calibration","Restore calibration","Save system settings") or
            kind.startswith("Apply ") and kind.endswith(" profile") or
            kind=="Enable" and live is not None and live["data"].get(7)==0)


class SnapshotCancelled(RuntimeError):
    pass


class ModePreflightError(ValueError):
    """Local mode-profile validation failed before any controller write."""

class FollowLink(NamedTuple):
    leader: "NativeDashboard"
    generation: int
    position: PositionFollow
    profile: tuple


def read_snapshot(client,full=False,cancel=None,settings_cache=None,monitor=False,progress_cache=None):
    started=time.monotonic();requests=0;cached_reads=[]
    packed=bool(monitor and not full and getattr(client,'packed_monitor',False))
    groups={}
    def metrics(result):
        result.update(acquisition_seconds=time.monotonic()-started,transactions=requests,cached_fields=tuple(cached_reads),packed_monitor=packed)
        return result
    def check():
        if cancel is not None and cancel.is_set():
            raise SnapshotCancelled("Telemetry cancelled for Disable")
    def wire_exchange(op,args,n):
        nonlocal requests
        check();requests+=1;return client.exchange(op,args,n)
    def grouped(selector):
        if not packed or selector not in MONITOR_FIELDS:return None
        group,shift,width=MONITOR_FIELDS[selector]
        if group not in groups:
            value=wire_exchange(0x8d,[group],4)
            # Sentinel is exact overflow/unknown. Read the original scalar
            # selector rather than truncating invalid/native 32-bit values.
            groups[group]=None if value==0xffffffff else value
        value=groups[group]
        return None if value is None else (value>>shift)&((1<<width)-1)
    def query(i):
        nonlocal requests
        check()
        value=grouped(i)
        if value is not None:return value
        requests+=1;return client.query(i)
    def exchange(op,args,n):
        check()
        value=grouped(args[0]) if op==0x8d and n==4 else None
        return wire_exchange(op,args,n) if value is None else value
    check()
    if not hasattr(client,"abi"):client.identify()
    check()
    if getattr(client,"shared_endpoint",None) is not None:
        client.verify_shared_adapter()
        requests+=1
        check()
    warnings=[]
    try:ext=native.read_extension(client,exchange,progress_cache=progress_cache if monitor and not full else None)
    except (IOError,ValueError) as exc:
        if monitor:raise
        ext=None;warnings.append("Extended capabilities: "+str(exc))
    if ext is not None:
        client.rework=True
        # One discovery read per session/full refresh, not every monitor poll.
        if full or not hasattr(client,'independent_ramps'):
            try:client.independent_ramps=exchange(0x8d,[0xec],4)==0x41535931
            except (IOError,ValueError):client.independent_ramps=False
        ext['independent_ramps']=bool(client.independent_ramps)
        if full or not hasattr(client,'transport_config'):
            try:client.transport_config=exchange(0x8d,[0xe7],4)==0x55415231
            except (IOError,ValueError):client.transport_config=False
        ext['transport_config']=bool(client.transport_config)
        if full or not hasattr(client,'calibration_restore'):
            try:client.calibration_restore=exchange(0x8d,[0xe6],4)==native.CALIBRATION_RESTORE_SIGNATURE
            except (IOError,ValueError):client.calibration_restore=False
        ext['calibration_restore']=bool(client.calibration_restore)
        if full or not hasattr(client,'packed_monitor'):
            try:client.packed_monitor=wire_exchange(0x8d,[0xcf],4)==native.MONITOR_SIGNATURE
            except (IOError,ValueError):client.packed_monitor=False
        ext['packed_monitor']=bool(client.packed_monitor)
    else:packed=False
    guarded=bool(ext is not None or getattr(client,"abi",None) in (0x00010002,0x00010003,0x00010004,0x00010005))
    # During the original blocking foreground calibration, never present the
    # temporary gains/mode or ordinary enable state as a synchronized report.
    if ext and ext['cal_state'] in native.CAL_BUSY_STATES:
        if hasattr(client,'vector_offsets'):del client.vector_offsets
        return metrics({"cal_busy":True,"extension":ext,"received":time.monotonic()})
    # Startup ADC offsets are constant between controller initializations.
    # Refresh on full acquisition/reconnect, never during ordinary polling.
    if full or not hasattr(client,'vector_offsets'):
        client.vector_offsets=None
        if ext is not None:
            try:
                if exchange(0x8d,[0xe8],4)==0x43555231:
                    offsets=(exchange(0x8d,[0xe9],4),exchange(0x8d,[0xea],4))
                    if current_vector.valid_offsets(offsets):client.vector_offsets=offsets
            except (IOError,ValueError):pass # Optional visualization only.
    if full or not hasattr(client,"tuning_capable"):
        try:client.tuning_capable=exchange(0x8d,[0xfa],4)==0x54554e45
        except (IOError,ValueError):client.tuning_capable=False
    fields=range(len(FIELDS)) if full else LIVE_FIELDS
    data={};pulse_stamp=None
    # Only slowly changing presentation values may be reused. Admission,
    # calibration, motion state, direction and encoder fields remain live.
    cached_fields=SLOW_MONITOR_FIELDS if monitor and not full and settings_cache is not None else (4,13) if not full and settings_cache is not None else ()
    for i in fields:
        if i in OPTIONAL_FIELDS or i in ENCODER_FIELDS:continue
        data[i]=query(i)
    def optional_status(name,selector):
        try:
            value=exchange(0x8d,[selector],4)
            if value in (0,1):return value
            warnings.append(name+" unavailable: "+hex(value))
        except (IOError,ValueError) as exc:
            if monitor:raise
            warnings.append(name+": "+str(exc))
        return None
    inhibit=optional_status("PC inhibit",0xfc) if guarded else None
    owner=optional_status("PC ownership",0xfb) if guarded else None
    storage=optional_status("Storage fault",0xf2) if guarded else None
    if guarded:
        check()
        try:
            if packed:
                calibration=exchange(0x8d,[0xf3],4)
                if calibration not in (0,1):raise IOError('Invalid calibration fault readback')
            else:
                requests+=1;calibration=client.calibration_fault()
        except (IOError,ValueError) as exc:
            if monitor:raise
            calibration=None;warnings.append("Calibration fault: "+str(exc))
    else:calibration=None
    # Unknown control state remains read-only, not a lost serial connection.
    # Once this controller advertised the primary native extensions, a missing
    # extension response is an incomplete control snapshot, not a downgrade
    # to a legacy ABI. Keep diagnostics usable without admitting movement.
    extension_missing=bool(getattr(client,"rework",False) and ext is None)
    if extension_missing:warnings.append("Native extension status unavailable")
    verified=guarded and not extension_missing and all(v in (0,1) for v in (inhibit,owner,storage,calibration))
    if not verified:warnings.append("Native control status incomplete; motion and writes unavailable")
    invalid={FIELDS[i]:data[i] for i in FLAG_FIELDS if i not in ENCODER_FIELDS and data[i] not in (0,1)}
    if data[0] not in (0,1,2):invalid["Control mode"]=data[0]
    if data[6] not in (0,1,2):invalid["Enable mode"]=data[6]
    if data[25] not in (0,1,2):invalid["UART motion state"]=data[25]
    if invalid:raise IOError("Invalid controller readback: "+", ".join("{}={}".format(k,v) for k,v in invalid.items()))
    for i in fields:
        if i not in OPTIONAL_FIELDS:continue
        if i in cached_fields and settings_cache.get(i) is not None:
            data[i]=settings_cache[i];cached_reads.append(i);continue
        try:
            if i==28:
                before=time.monotonic();data[i]=query(i);pulse_stamp=(before+time.monotonic())/2
            else:data[i]=query(i)
        except (IOError,ValueError) as exc:
            if monitor:raise
            data[i]=None;warnings.append(FIELDS[i]+": "+str(exc))
    check()
    if 2 in data and data[2] is not None and hasattr(client,"address") and data[2]!=client.address:
        raise IOError("Native address changed during snapshot")
    # Read calibration validity immediately before the position request.
    # The wire client can reuse these four fresh values instead of querying
    # them twice per poll. Other clients retain the existing interface.
    for i in ENCODER_FIELDS:data[i]=query(i)
    if data[35] not in (0,1):raise IOError("Invalid native readback: LUT ready={}".format(data[35]))
    try:
        if native.startup_diagnostic(data[39]):sample=None
        elif hasattr(client,"encoder_sample_from_snapshot"):
            if data[0] in (1,2) and all(data[i]==v for i,v in ((34,0),(35,1),(36,1),(37,1))):requests+=1
            sample=client.encoder_sample_from_snapshot(data,check)
        elif hasattr(client,"encoder_sample_checked"):sample=client.encoder_sample_checked(data[0],check)
        else:sample=client.encoder_sample(data[0])
    except (IOError,ValueError) as exc:
        if monitor:raise
        sample=None;warnings.append("Encoder position: "+str(exc))
    # Older firmware returns 0xffffffff for unknown diagnostic selectors.
    display_origin=None
    if ext and (full or getattr(client,"display_origin_capable",None) is not False):
        try:
            status=exchange(0x8d,[0xe4],4)
            if status in (0x5a455230,0x5a455231,0x5a455232,0x5a455233):
                client.display_origin_capable=True
                client.direction_capable=status in (0x5a455232,0x5a455233)
            elif status in (0,0xffffffff) and not getattr(client,"display_origin_capable",False):client.display_origin_capable=False
            else:raise IOError("Invalid display reference status")
            if status in (0x5a455231,0x5a455233):
                display_origin=exchange(0x8d,[0xe5],4)
                if exchange(0x8d,[0xe4],4)!=status:display_origin=None
        except (IOError,ValueError) as exc:
            if monitor:raise
            warnings.append("Display reference: "+str(exc))
    raw_encoder=None
    if ext and (full or getattr(client,"raw_encoder_capable",None) is not False):
        try:
            encoded=exchange(0x8d,[0xe3],4)
            if 0x10000<=encoded<=0x14000:
                client.raw_encoder_capable=True
                if encoded>0x10000 and not data.get(34):raw_encoder=encoded-0x10001
            elif encoded in (0,0xffffffff) and not getattr(client,"raw_encoder_capable",False):client.raw_encoder_capable=False
            else:raise IOError("Invalid raw encoder diagnostic")
        except (IOError,ValueError) as exc:
            if monitor:raise
            warnings.append("Raw encoder: "+str(exc))
    # Final state checks belong after the reference and raw encoder reads,
    # so the UI does not publish an earlier status after a delayed reply.
    if packed:
        for group in (0xd0,0xd1,0xd4):groups.pop(group,None)
    if query(0)!=data[0] or query(24)!=data[24] or query(5)!=data[5]:
        raise IOError("Native mode/output/direction changed during snapshot; read again")
    if packed:
        # The end-of-acquisition groups already include these fields.
        # Use them rather than the older first group; a finite move may
        # finish normally during acquisition. Do not issue extra grouped
        # requests unless the existing overflow sentinel requires scalars.
        for i in (6,7):
            if query(i)!=data[i]:
                raise IOError("Native enable/protection changed during snapshot; read again")
        for i in (25,26,31):
            value=query(i)
            if value not in ((0,1,2) if i==25 else (0,1)):
                raise IOError("Invalid final controller readback: "+FIELDS[i])
            data[i]=value
    # A sweep can be queued during ordinary telemetry. Never expose the
    # temporary settings or an earlier calibration state as current.
    if ext:
        final_state=exchange(0x8d,[0xf1],4)
        if final_state in native.CAL_BUSY_STATES:
            current=native.read_extension(client,exchange)
            if current and current['cal_state'] in native.CAL_BUSY_STATES:
                return metrics({"cal_busy":True,"extension":current,"received":time.monotonic()})
            raise IOError("Native calibration state changed during snapshot; read again")
        if final_state!=ext['cal_state']:raise IOError("Native calibration state changed during snapshot; read again")
        if packed:
            if exchange(0x8d,[0xf6],4)!=ext['gates']:raise IOError("Native physical gate state changed during snapshot; read again")
            if query(39)!=data[39]:raise IOError("Native startup state changed during snapshot; read again")
    check()
    return metrics({"vector_offsets":getattr(client,"vector_offsets",None),"direction_capable":getattr(client,"direction_capable",False),"raw_encoder":raw_encoder,"display_origin":display_origin,"display_origin_capable":getattr(client,"display_origin_capable",False),"data":data,"inhibit":inhibit,"owner":owner,"storage":storage,"calibration":calibration,"sample":sample,"received":time.monotonic(),"pulse_stamp":pulse_stamp,"extension":ext,"warnings":warnings,"verified":verified,"trial_supported":client.tuning_capable})


def confirm_shutdown(client,result):
    """Confirm post-stop readback, including physical gate status on native extensions."""
    ext=result.get("extension")
    if getattr(client,"rework",False) and ext is None:
        raise IOError("PWM gate shutdown readback unavailable")
    if ext is not None and ext.get("gates")!=0:
        raise IOError("PWM gate shutdown not confirmed")
    if result.get("cal_busy"):
        raise IOError("Calibration cancellation not yet confirmed; retry Disable or use independent stop")
    data=result["data"]
    if result.get("inhibit")!=1 or data.get(24)!=0 or data.get(25)!=0:
        raise IOError("Output disable and motion stop not confirmed")
    return result

def disconnect_hold_ready(result):
    """Only leave an explicitly configured, healthy stationary UART hold energized."""
    if not result or not result.get("verified") or result.get("warnings") or result.get("cal_busy"):
        return False
    d=result.get("data",{});ext=result.get("extension") or {}
    return (result.get("owner")==1 and result.get("inhibit")==0
            and result.get("calibration")==result.get("storage")==0
            and d.get(0)==2 and d.get(6)==2 and d.get(7)==1
            and d.get(24)==d.get(31)==1 and d.get(25)==d.get(26)==d.get(34)==d.get(39)==0
            and all(d.get(i)==1 for i in (35,36,37))
            and ext.get("gates")==3 and ext.get("cal_state") in (0,4))

def position_text(count,unit,lead):
    factor=units.scale(unit,lead)
    return "{:,.0f} ct".format(count) if unit=="Counts" else "{:,.3f} {}".format(count*factor,{"Degrees":"°","Revolutions":"rev","Millimeters":"mm","Inches":"in"}[unit])


def stall_recovery_ready(result):
    """Only acknowledge an isolated stall with verified disabled output."""
    if not result or not result.get("verified") or result.get("warnings") or result.get("storage") or result.get("calibration"):return False
    d=result.get("data",{});ext=result.get("extension") or {}
    return (result.get("owner")==1 and result.get("inhibit")==1 and ext.get("gates")==0
            and ext.get("cal_state") in (0,4) and d.get(26)==1 and d.get(24)==d.get(25)==d.get(31)==d.get(39)==0
            and d.get(0) in (1,2) and d.get(34)==0 and all(d.get(i)==1 for i in (35,36,37)) and d.get(7)==1)

class NativeDashboard:
    def __init__(self,app,device,opener):
        self.app=app;self.device=device;self.opener=opener
        self.client=None;self.future=None;self.kind=None
        self.live=None;self.cached=None;self.full={};self.last_error=""
        self.disable_pending=False;self.close_pending=False;self.reopen=False;self.exit_app=False;self.close_hold_pending=False;self.lost_stationary_hold=False
        self.next_poll=0;self.failures=0;self.initial_read_only=True;self.initial_connection_error=None;self.settings_poll_at=0;self.last_monitor_stamp=None;self.monitor_period=None;self.graph_draw_at=0
        self.previous=None;self.position=None;self.speed=None
        self.history=deque(maxlen=6000);self.frozen=[];self.frozen_origin=None
        self.vector_history=deque(maxlen=6000);self.vector_frozen=[]
        self.start_time=time.monotonic()
        self.timing=TimingObservation()
        self.cancel=Event();self.poll_cancel=Event();self.pending_action=None
        self.progress_events=SimpleQueue()
        self.absolute_updates=SimpleQueue()
        self.origin=None;self.target=None;self.first=True;self.enable_confirmed=False;self.recovery_attempted=False
        self.velocity=None;self.cal_busy=False;self.hold_active=False;self.hold_stop_pending=False;self.auto_stop_sent=False
        self.follow=None;self.follow_generation=0;self.follow_dialog=None;self.follow_stop_reason=""
        self.motion_choice=tk.StringVar(value="Increment")
        self.motion_selector=ttk.Frame(app.dashboard_motion)
        choices=ttk.Frame(self.motion_selector)
        self.motion_tools=ttk.Frame(self.motion_selector)
        theme.wrap_control_groups(self.motion_selector,choices,self.motion_tools)
        self.motion_tools.grid(row=1,column=0,sticky="w",pady=(3,0))
        ttk.Label(choices,text="UART movement").pack(side="left")
        self.motion_picker=ttk.Combobox(choices,textvariable=self.motion_choice,values=MOTION_LABELS,state="readonly",width=28)
        self.motion_picker.pack(side="left",padx=4);self.motion_picker.bind("<<ComboboxSelected>>",lambda _:(self.hold_release(abort=True),self.controls()))
        self.follow_button=ttk.Button(self.motion_tools,text="Follow controller…",command=self.choose_follow_leader)
        app.dashboard_stop.configure(text="Stop motion",command=self.stop_motion,style="Brake.TButton")
        self.pages=NativePages(self)
        if app.controller_windows is not None:self.follow_button.pack(side="left",padx=4)
        for cv in (app.graph,self.pages.trace_canvas):
            cv.bind("<Motion>",lambda e,c=cv:native_graph.cursor(c,e),add="+")
            cv.bind("<Leave>",lambda _,c=cv:c.delete("cursor"),add="+")
    def progress(self,description,done=0,total=0):
        # Safe worker-to-UI delivery, never access Tk from the worker.
        self.progress_events.put((description,done,total))
    def render_progress(self):
        latest=None
        while True:
            try:latest=self.progress_events.get_nowait()
            except Empty:break
        if latest is None:return
        description,done,total=latest
        a=self.app
        a.operation_text.set(description+(" {}/{}".format(done,total) if total else ""))
        if total:
            a.operation_bar.stop();a.operation_bar.configure(mode="determinate",maximum=total,value=done)
        elif str(a.operation_bar.cget("mode"))!="indeterminate":
            a.operation_bar.configure(mode="indeterminate");a.operation_bar.start(15)
    def schedule(self,kind,work):
        assert self.future is None
        self.render_progress()
        if kind!="poll":self.lost_stationary_hold=False
        client=self.client
        if kind in ("disable","Hold release") and getattr(client,"shared_endpoint",None) is not None:
            original=work
            def work():
                client.serial_priority=STOP
                try:return original()
                finally:client.serial_priority=NORMAL
        self.kind=kind;self.future=self.app.worker.submit(work)
        if kind not in ("poll","Follow move"):
            self.app.operation_text.set(kind+"…")
            self.app.operation_label.pack(side="right",padx=3)
            self.app.operation_bar.pack(side="right",padx=3)
            self.app.operation_bar.configure(mode="indeterminate",value=0)
            self.app.operation_bar.start(15)
    def start(self):
        a=self.app
        self.follow_generation+=1
        self.follow_stop_reason=""
        a.snapshot=None;a.clear_history();a.graph_paused.set(False)
        self.pages.navigate("Dashboard");self.controls()
        a.native_report_button.pack(side="left",padx=4);a.native_save_button.pack(side="left",padx=4)
        a.connection_text.set("CONNECTING")
        a.connect_button.configure(text="Connecting…",state="disabled")
        self.initial_read_only=True;self.initial_connection_error=None;self.failures=0
        self.readonly_reopen_used=False
        a.graph_picker.configure(values=native_graph.VIEWS)
        if a.graph_view.get() not in native_graph.VIEWS:a.graph_view.set("Drive demand" if a.graph_view.get()=="Load" else "Position")
        a.demand_label.configure(text="Drive demand")
        self.history.clear();self.frozen=[];self.vector_history.clear();self.vector_frozen=[];self.frozen_origin=None
        self.start_time=time.monotonic()
        self.recovery_attempted=False;self.enable_confirmed=False;self.first=True;self.origin=None;self.target=None;self.velocity=None;self.cal_busy=False;self.hold_active=False;self.hold_stop_pending=False;self.auto_stop_sent=False;self.cancel.clear()
        self.timing.clear()
        self.pages.planner.clear_confirmed_timing()
        self.cached=None;self.full.clear();self.previous=None;self.position=self.speed=None;self.settings_poll_at=0;self.last_monitor_stamp=None;self.monitor_period=None;self.graph_draw_at=0 # Never transfer previous-session readings.
        self.pages.stale_diagnostics("Connecting.")
        a.last_native_attempt="Connecting to {} / {} baud / address {}.".format(self.device,a.native_baud.get(),a.native_address.get())
        a.message.set("Reading controller settings — no writes or motion.")
        self.schedule("open",self.open_readonly)
    def open_readonly(self):
        # A USB/serial handle can become unusable when the device loses
        # power. Establish a new handle before a bounded read-only probe.
        # Never use this path to replay a motion or settings command.
        old=self.client;self.client=None
        if old is not None:close_controller(old)
        if self.cancel.is_set():raise SnapshotCancelled("Connection cancelled")
        self.app.traffic.event("Opening native "+self.device)
        self.client=self.opener(self.device)
        if isinstance(self.client,FactoryClient):self.client.traffic=self.app.traffic
        return self.read_initial()
    def read_initial(self):
        error=None
        for attempt in range(3):
            if self.cancel.is_set():raise IOError("Connection read cancelled")
            try:return read_snapshot(self.client,True,self.cancel)
            except (IOError,ValueError) as exc:
                error=exc
                if attempt<2:time.sleep(.15)
        raise error
    def available(self):
        return self.follow is None and self.pending_action is None and (self.future is None or self.kind=="poll") and not self.disable_pending and not self.close_pending and not self.hold_stop_pending
    def write_lock_reason(self):
        if self.live is None:return ""
        stage=native.startup_diagnostic(self.live["data"][39])
        if stage:return stage+". UART diagnostics are available."
        if self.live.get("storage"):return "Controller storage fault. Diagnostics and Disable remain available."
        return ""
    def ready(self,require_protection=True):
        if self.live is None or not self.live.get("verified") or self.cal_busy or not self.available():return False
        d=self.live["data"]
        return not (self.live["storage"] or self.live["calibration"] or d[26] or d[39] or (d[0] and d[34])) and (d[7]==1 or (not require_protection and d[7]==0)) and d[19]==65535
    def selected_motion(self):
        mode=MODE_LABELS.index(self.app.mode_choice.get()) if self.app.mode_choice.get() in MODE_LABELS else 1
        return mode if mode<2 else 2+MOTION_LABELS.index(self.motion_choice.get())
    def direction_factor(self):
        snapshot=self.live or self.cached
        return -1 if snapshot and snapshot.get("direction_capable") and snapshot["data"].get(5)==1 else 1
    def direction_labels(self):
        native=self.pages.native_positive.get()
        if native not in ("CW","CCW"):return ("− Negative","+ Positive")
        positive=native if self.direction_factor()==1 else ("CW" if native=="CCW" else "CCW")
        negative="CCW" if positive=="CW" else "CW"
        return ("− "+negative,"+ "+positive)
    def controls(self):
        a=self.app;d=self.live["data"] if self.live else {}
        negative,positive=self.direction_labels()
        a.dashboard_reverse.configure(text=negative);a.dashboard_forward.configure(text=positive)
        online=self.live is not None and self.available()
        write_locked=self.write_lock_reason()
        disabled=online and not write_locked and self.live.get("verified") and not self.cal_busy and self.live["inhibit"]==1 and not d[24] and not d[25] and (not self.live.get("extension") or self.live["extension"]["gates"]==0)
        ready=self.ready()
        selected=self.selected_motion()
        calibrated=bool(d.get(35)==d.get(36)==d.get(37)==1 and d.get(34)==0)
        extended=bool(self.live and self.live.get("extension"))
        move=ready and calibrated and selected>=2 and d[0]==2 and d[24]==1 and d[25]==0 and d[31]==1 and self.live["owner"]==1 and not self.live["inhibit"] and (not extended or uart_hold_state(self.live,True))
        switch_allowed=bool(online and not write_locked and self.live.get("verified") and not self.cal_busy)
        a.mode_picker.configure(values=MODE_LABELS,state="readonly" if switch_allowed else "disabled")
        # A failed/partial read is not proof that trajectory support is absent.
        # Retain the user\'s motion selection across link recovery; controls
        # remain blocked until fresh native readiness is verified.
        if self.live and self.live.get("verified") and not self.live.get("warnings") and not extended and self.motion_choice.get() not in ("Increment","Absolute"):
            self.motion_choice.set("Increment");selected=self.selected_motion()
        # Visibility is separate from mode selection: selecting UART does not
        # make the physical controller a UART controller until readback agrees.
        uart_visible=bool(self.live and self.live.get("verified") and d.get(0)==2 and selected>=2)
        visible_motion=selected if uart_visible else -1
        if uart_visible:
            if not self.motion_selector.winfo_manager():self.motion_selector.pack(fill="x",pady=3,before=a.dashboard_stop.master)
            self.motion_picker.configure(values=MOTION_LABELS if extended else ("Increment","Absolute"),state="readonly" if online and not self.hold_active and not d.get(25) else "disabled")
        else:self.motion_selector.pack_forget()
        self.follow_button.configure(text="Stop following" if self.follow else "Follow controller…",
                                     state="normal" if self.follow or (online and not write_locked) else "disabled")
        a.apply_mode_button.configure(text="Apply mode",state="normal" if switch_allowed and min(selected,2)!=d[0] else "disabled")
        a.save_mode_button.configure(state="disabled")
        a.save_mode_button.pack_forget()
        # Actual native readback, not a remembered toggle preference.
        verified=bool(self.live and self.live.get("verified"))
        released=verified and not self.live["inhibit"]
        edits=self.pages.pending_controller_edits() if disabled else ""
        can_hold=(ready or (d.get(0)==2 and self.ready(False))) and disabled and min(selected,2)==d[0] and (not selected or calibrated) and not edits
        if native.startup_diagnostic(d.get(39,0)):
            a.dashboard_enable.configure(text="Enable",style="Enable.TButton",state="disabled")
        elif released or self.cal_busy or (self.future is not None and self.kind in ("Enable","PID trial","Performance test","Calibration","Mode")):
            a.dashboard_enable.configure(text="Disable",style="Stop.TButton",state="normal" if self.client is not None and not self.close_pending and not self.disable_pending else "disabled")
        elif not verified and self.client is not None and self.cached is not None:
            a.dashboard_enable.configure(text="Disable",style="Stop.TButton",state="normal" if not self.close_pending and not self.disable_pending else "disabled")
        else:
            a.dashboard_enable.configure(text="Enable",style="Enable.TButton",state="normal" if can_hold else "disabled")
        input_error=self.pages.motion_input_error(selected) if move else ""
        for b in (a.dashboard_forward,a.dashboard_reverse):
            b.configure(state="normal" if uart_visible and move and not input_error and selected!=6 and (selected==2 or extended) else "disabled")
            if uart_visible and selected!=6:b.grid()
            else:b.grid_remove()
        # STOP is independent of the UART panel and must remain accessible.
        a.dashboard_stop.grid_configure(column=2 if uart_visible and selected!=6 else 0,columnspan=1 if uart_visible and selected!=6 else 3)
        shared=bool(self.live and self.live.get("display_origin_capable"))
        a.zero_button.configure(text="Set zero" if shared else "Set local zero",
            state="normal" if self.can_zero() else "disabled")
        for mode,panel in a.motion_panels.items():
            if visible_motion==6 and mode==1:panel.grid()
            else:panel.grid_remove()
        for mode,buttons in a.motion_buttons.items():
            for b in buttons:b.configure(state="normal" if move and visible_motion==6 and mode==1 and not input_error and self.origin is not None and self.position is not None else "disabled")
        a.increment_row.pack_forget()
        a.arm_button.configure(state="disabled");a.motor_current_picker.configure(state="disabled")
        a.dashboard_stop.configure(text="Stop motion",state="normal" if self.can_stop_motion() else "disabled")
        a.dashboard_ack.configure(state="normal" if disabled and d.get(26) else "disabled")
        hints=("External STEP/DIR; native EN mode applies.","External STEP/DIR; native EN mode applies.","Click a direction to move by the selected increment.","Continuous rotation: click a direction to start; Stop motion retains holding torque. Disable removes output. Lease expiry disables output.","Press and hold a direction button; release to stop and hold position.","Experimental bounded raw torque request; not calibrated N·m. Direction buttons apply the demand.","Enter a target coordinate and click Absolute move. Set local zero first.")
        if self.client is None:hint="Connecting — select mode after readback."
        elif self.cal_busy:hint="Calibration in progress. Disable cancels the sweep."
        elif write_locked:hint=write_locked
        elif self.follow:hint="Following Controller {}. Stop motion ends following and retains healthy position hold.".format(self.follow.leader.app.controller_number)
        elif not self.available():hint="Controller busy — Disable remains available."
        elif not online or not self.live.get("verified"):hint="Control state unknown; use Diagnostics to inspect communication."
        elif not self.live["inhibit"] and not self.live["owner"]:hint="Monitoring only. Apply a mode to take control automatically, or Disable before editing settings."
        elif disabled and not d.get(7):hint=("Protection is off. Enable can explicitly enable and save Protection before energizing." if d.get(0)==2 else "Enable Protection in Motor setup → System before enabling the motor.")
        elif disabled and d.get(0) and not calibrated:hint="Encoder not calibrated or faulted. Check Calibration before enabling."
        elif disabled and not ready:hint="Inspect the fault/status below before enabling."
        elif disabled and min(selected,2)!=d[0]:hint="Switch mode to apply the selected operating mode."
        elif disabled and edits:hint=edits
        elif disabled:hint="Motor output released. Use Enable to energize the selected mode."
        elif uart_waiting_for_en(self.live):hint="UART armed; waiting for active {} EN input. Disable disarms output.".format("LOW" if d[6]==0 else "HIGH")
        elif not d[24]:hint="PC inhibit released; waiting for native EN input or motor readiness."
        elif uart_hold_state(self.live,True):hint="UART position loop enabled (readback). Physical torque is not verified. Disable releases output."
        elif d[0]==2 and not d[25]:hint="UART enable readback incomplete; inspect controller status before motion."
        else:hint="Motor enabled. Apply a mode to switch with output inhibited; Disable before editing settings."
        if input_error:hint="Motion blocked: "+input_error+". "+hint
        a.dashboard_hint.set(hint if self.follow or write_locked else hint+" "+hints[selected])
        if not uart_visible and self.pages.planner.frame.winfo_manager():
            self.pages.planner.frame.pack_forget();self.pages.planner_button.configure(text="Motion planner")
        self.pages.native_motion_controls(visible_motion,extended,move and uart_visible)
        self.pages.controls(online,disabled,ready)
    def action(self,kind,fn,confirm=None,full=False):
        a=self.app
        read_only=kind in ("Read settings","Diagnostic read")
        def admissible():
            return (self.client is not None and self.live is not None and
                (read_only or self.live.get("verified") and not self.write_lock_reason()) and
                not self.cal_busy and self.available() and (self.velocity is None or kind=="Mode"))
        if not admissible():
            a.message.set(self.write_lock_reason() or "Controller busy, moving or link unknown. Disable remains available.");return False
        endpoint=getattr(self.client,"shared_endpoint",None)
        if endpoint is not None and bus_maintenance(kind,self.live):
            try:endpoint.check_exclusive()
            except SharedUARTBusy as exc:
                a.message.set(str(exc));return False
        if confirm and not messagebox.askyesno("Confirm "+kind,confirm,parent=a.root):return False
        # A modal confirmation may have allowed a fault or shutdown to
        # arrive. Recheck before queueing; native handlers recheck again.
        if not admissible():
            a.message.set("Controller state changed; inspect status before trying again.");return False
        if self.future is not None:
            self.pending_action=(kind,fn,full)
            self.poll_cancel.set()
            self.controls();a.message.set(kind+" queued after current read…");return True
        self.run_action(kind,fn,full);return True
    def run_action(self,kind,fn,full):
        self.cancel.clear()
        expected_uart=kind=="Enable" and bool(self.live and self.live["data"][0]==2)
        if kind not in ("Mode","manual-read","Diagnostic read","Read settings") and not kind.startswith("Capture "):self.initial_read_only=False
        if kind in ("Hold jog","Velocity","Jog","Raw torque","Move","Enable","Calibration","PID trial","Performance test"):self.auto_stop_sent=False
        def work():
            if not self.cancel.is_set() and getattr(self.client,"shared_endpoint",None) is not None:
                self.client.verify_shared_adapter()
            if self.cancel.is_set():raise SnapshotCancelled("Action cancelled before transmission")
            read_error=None
            try:value=fn(self.client)
            except ValueError as exc:
                if kind not in ("Read knots","Restore calibration") or self.cancel.is_set():raise
                # A valid negative response is a calibration problem, not
                # evidence that the serial connection disappeared.
                value=None;read_error=str(exc)
            if kind=="manual-read":return value
            result=read_snapshot(self.client,full,self.cancel)
            if kind=="Mode":
                value,note=value
                result["mode_hold_note"]=note
                d=result.get("data",{});ext=result.get("extension") or {}
                armed=note.endswith("hold confirmed.") or note.startswith("UART selected; armed")
                disabled=(result.get("verified") and result.get("owner")==1 and result.get("inhibit")==1
                          and d.get(24)==d.get(25)==d.get(31)==0 and ext.get("gates")==0)
                if not result.get("verified") or result.get("warnings") or not ((uart_hold_state(result,True) or uart_waiting_for_en(result)) if armed else disabled):
                    self.client.stop_disable()
                    result=confirm_shutdown(self.client,read_snapshot(self.client,full=True))
                    result["mode_hold_note"]="Mode selected; output inhibited because final enable readback was not confirmed."
                elif armed:
                    result["mode_hold_note"]="UART selected; hold confirmed by controller readback (physical torque unverified)." if uart_hold_state(result,True) else "UART selected; armed and waiting for physical EN input."
            if expected_uart:
                if uart_hold_state(result,True):
                    result["enable_hold_note"]="UART hold confirmed by controller readback; physical torque unverified."
                elif uart_waiting_for_en(result):
                    result["enable_hold_note"]="UART armed; waiting for physical EN input."
                else:
                    self.client.stop_disable()
                    result=confirm_shutdown(self.client,read_snapshot(self.client,full=True))
                    result["enable_hold_note"]="UART hold readback failed; output inhibited. Inspect controller status."
                    value=False
            result["action_value"]=value
            if read_error:result["calibration_read_error"]=read_error
            return result
        endpoint=getattr(self.client,"shared_endpoint",None)
        if endpoint is not None and bus_maintenance(kind,self.live):
            operation=work
            def work():
                with endpoint.exclusive():return operation()
        self.schedule(kind,work);self.controls();self.app.message.set(kind+" requested…")
    def diagnostic_read(self,request):
        # A failed normal snapshot must not hide the one tool which can
        # help diagnose it. This path accepts only the native read whitelist.
        if self.client is None or not self.available() or self.cal_busy:
            self.app.message.set("Serial port unavailable or busy.");return False
        if self.velocity is not None:
            self.app.message.set("Disable continuous motion before manual diagnostics.");return False
        try:native.parse_diagnostic(request)
        except ValueError as exc:self.app.message.set(str(exc));return False
        fn=lambda c:native.diagnostic_read(c,request)
        if self.future is not None:
            self.pending_action=("manual-read",fn,False);self.poll_cancel.set();self.controls()
        else:self.run_action("manual-read",fn,False)
        return True
    def apply_mode(self):
        if self.pages.restore_error:
            self.app.message.set("Restore profiles unavailable; repair or move the local file and reconnect.");return
        mode=MODE_LABELS.index(self.app.mode_choice.get())
        profiles={k:dict(v) for k,v in self.pages.mode_profiles.items()}
        location=self.pages.mode_file
        target=MODE_LABELS[mode]
        if not self.live or not self.live.get("verified") or self.live["data"][0]==mode:return
        allow_protection=False
        if mode==2 and self.live["data"].get(7)==0:
            allow_protection=messagebox.askyesno("UART position hold","Protection is off. Enable stall protection and engage stationary hold after switching to UART? No leaves the motor inhibited.",parent=self.app.root)
        def work(c):
            # Validate all destination values and the saved-file baseline
            # before releasing torque or writing anything to the controller.
            from . import mode_profiles as mode_profiles
            try:
                mode_profiles.preflight(mode,profiles,location,self.cancel)
            except (OSError,ValueError) as exc:
                raise ModePreflightError(str(exc)) from exc
            self.initial_read_only=False
            c.stop_disable()
            shutdown=confirm_shutdown(c,read_snapshot(c,cancel=self.cancel))
            if not shutdown.get("verified") or shutdown.get("owner")!=1:
                raise IOError("PC ownership and disabled state not confirmed; no mode write sent")
            if self.cancel.is_set():raise SnapshotCancelled("Mode change cancelled")
            switched=self.pages.switch_mode(c,mode,profiles,location,self.cancel)
            if mode!=2:return switched,""
            if self.cancel.is_set():raise SnapshotCancelled("Mode change cancelled")
            snapshot=read_snapshot(c,cancel=self.cancel)
            if not uart_hold_state(snapshot,False,require_protection=not allow_protection):
                return switched,"UART selected; output remains inhibited. Check protection, calibration and controller status."
            try:
                if snapshot["data"][7]==0:
                    enabled=c.prepare_protected_uart_enable(True,self.cancel)
                else:enabled=c.release_inhibit(self.cancel)
                final=read_snapshot(c,cancel=self.cancel)
                if not (uart_hold_state(final,True) or uart_waiting_for_en(final)):
                    raise IOError("Stationary hold or armed external EN state not confirmed")
            except (ValueError,IOError) as exc:
                c.stop_disable()
                confirm_shutdown(c,read_snapshot(c))
                if self.cancel.is_set():raise SnapshotCancelled("Mode hold cancelled")
                return switched,"UART selected; hold unavailable, output inhibited: "+str(exc)
            return switched,("UART selected; stationary position hold confirmed." if uart_hold_state(final,True) else "UART selected; armed and waiting for physical EN input.")
        self.action("Mode",work,full=True)
    def sync_transport(self):
        c=self.client
        if c is None or getattr(c,"shared_endpoint",None) is not None:return
        baud,address=c.port.baudrate,c.address
        self.app.native_baud.set(str(baud));self.app.native_address.set("{:02X}".format(address))
        self.opener=lambda port:open_controller(port,baud,address)
        self.pages.transport_baud.set(str(baud));self.pages.transport_address.set("{:02X}".format(address))
    def change_transport(self,baud,address):
        if getattr(self.client,"shared_endpoint",None) is not None:
            self.app.message.set("Set baud and address from the controller menu or connect it individually to make this change.")
            return
        self.action("UART transport",lambda c:c.change_transport(baud,address,self.cancel),
                    "Change the controller's stored UART setting while output is inhibited? Studio will reconnect at the requested setting. If communication is lost, check the OLED and reconnect manually.",True)
    def toggle_motor(self):
        if self.app.dashboard_enable.cget("text")=="Disable":
            self.disable();return
        if not self.live or not self.live.get("verified"):return
        self.enable()
    def enable(self):
        mode=MODE_LABELS.index(self.app.mode_choice.get())
        allow_protection=(mode==2 and self.live is not None and self.live["data"].get(7)==0)
        if not self.ready(not allow_protection):return
        if not self.live["inhibit"] or self.live["data"][0]!=mode:return
        edits=self.pages.pending_controller_edits()
        if edits:self.app.message.set(edits);return
        def work(c):
            if c.identify()!=mode:raise ValueError("Apply the selected mode first")
            if mode==2 and allow_protection:
                return c.prepare_protected_uart_enable(True,self.cancel)
            return c.release_inhibit(self.cancel)
        prompt="Confirm safe clearance, appropriate current and an independent power cutoff. "
        if allow_protection:prompt+="Stall Protection is OFF. Turn it ON and save this setting before enabling? "
        prompt+=("Arm UART position hold? The native controller samples a new hold reference when the selected EN input policy permits output. No movement command will be sent. Keep the shaft stationary during enable." if mode==2 else "Enable motor output?")
        self.action("Enable",work,prompt+" External EN may be ignored in Hold." if allow_protection or not self.enable_confirmed else None)
    def ack(self):
        self.action("Acknowledge fault",lambda c:c.acknowledge_stall())
    def can_zero(self):
        live=self.live
        if not live or not live.get("verified") or not self.available() or self.cal_busy or self.position is None:return False
        d=live["data"]
        if d[0] not in (1,2) or d[25] or d[26] or d[34] or not all(d[i]==1 for i in (35,36,37)) or live["calibration"] or live["storage"]:return False
        if live["inhibit"] and not d[24]:return not live.get("display_origin_capable") or live["owner"]==1
        return bool(live.get("display_origin_capable") and live["owner"]==1 and d[0]==2 and d[24]==1 and self.speed is not None and abs(self.speed)<64)
    def zero(self):
        if self.live and self.live.get("display_origin_capable"):
            if not self.can_zero():return
            def work(c):
                if self.cancel.is_set():raise ValueError("Zero cancelled")
                native.set_shared_zero(c,self.cancel)
            self.action("Set zero",work)
            return
        if self.live is None or not self.live["inhibit"] or self.live["data"][24] or self.position is None:return
        # Set zero changes only the display coordinate, not calibration or flash.
        if not (self.live and self.live.get("verified") and self.live["inhibit"] and
                not self.live["data"][24] and not self.live["data"][25] and self.position is not None and
                self.live["data"][0] in (1,2) and not self.live["data"][34] and
                all(self.live["data"][i]==1 for i in (35,36,37)) and not self.live["calibration"] and
                not self.live["storage"] and self.available()):
            self.app.message.set("Controller state changed; release and verify encoder before setting zero.");return
        self.origin=self.position;self.target=None;self.clear();self.units()
    def move(self,degrees,target=None,expected_geometry=None):
        try:
            value=Decimal(str(degrees))
            if not value.is_finite() or not 0<abs(value)<=360:raise ValueError("Finite increments must be nonzero and no more than one revolution")
            speed,profile=self.pages.motion_values()
        except (ValueError,ArithmeticError) as exc:self.app.message.set(str(exc));return
        expected_direction=self.live["data"].get(5) if self.live and self.live.get("direction_capable") else None
        def work(c):
            # Reject a changed native sign convention before issuing motion.
            if expected_direction is not None and c.query(5)!=expected_direction:raise ValueError("Direction changed; no move sent")
            # Native finite dispatch verifies ownership, calibration, protection, idle and output before writing.
            count=c.start_increment(value,speed,profile,self.cancel,expected_geometry=expected_geometry)
            return (str(value),count,target)
        self.action("Move",work)
    def move_steps(self,direction):
        selected=self.selected_motion()
        if selected<2 or not self.live or not self.live.get("verified") or self.live["data"].get(0)!=2:return
        error=self.pages.motion_input_error(selected)
        if error:self.app.message.set(error);return
        if selected in (4,6):return # Hold uses press/release; absolute has its own button.
        if selected in (3,5):
            self.start_leased(selected,direction);return
        try:distance=self.pages.planned_jog_values()
        except ValueError as exc:self.app.message.set(str(exc));return
        self.move(direction*self.direction_factor()*distance,expected_geometry=(self.live["data"].get(11),self.full.get(3)))
    def hold_press(self,direction):
        a=self.app
        if a.mode_choice.get()!=MODE_LABELS[2] or self.motion_choice.get()!="Hold-to-jog":return None
        if self.hold_active or not self.ready() or self.live["data"].get(0)!=2 or self.pages.motion_input_error(4):return "break"
        d=self.live["data"]
        if not self.live.get("owner") or self.live.get("inhibit") or d[24]!=1 or d[25] or d[31]!=1 or not self.live.get("extension") or self.live["extension"]["gates"]!=3:return "break"
        self.hold_active=True
        if not self.start_leased(3,direction,hold=True):self.hold_active=False
        return 'break'
    def hold_release(self,abort=False):
        if self.hold_active:
            if abort:self.disable()
            else:self.stop_motion()
            return 'break'
        if self.app.mode_choice.get()==MODE_LABELS[2] and self.motion_choice.get()=="Hold-to-jog":return 'break'
        return None

    def choose_follow_leader(self):
        if self.follow:
            self.end_follow("Stopped by operator")
            return
        if self.follow_dialog is not None and self.follow_dialog.winfo_exists():
            self.follow_dialog.lift()
            return
        app=self.app
        candidates=[window.native for window in app.controller_windows.sessions.values()
                    if window.native is not None and window.native.live is not None and
                    self.follow_source_available(window.native)]
        if not candidates:
            app.message.set("No independent leader is ready. Check the other controller's connection and current operation.")
            return
        win=self.follow_dialog=tk.Toplevel(app.root)
        win.title("Controller {} follows…".format(app.controller_number));win.transient(app.root)
        frame=ttk.Frame(win,padding=12);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="Leader controller").pack(anchor="w")
        names=["Controller {} · {} / {}".format(leader.app.controller_number,leader.device,leader.app.native_address.get()) for leader in candidates]
        picker=ttk.Combobox(frame,state="readonly",values=names,width=36)
        picker.current(0);picker.pack(fill="x",pady=4)
        reverse=tk.BooleanVar(master=win,value=False)
        ttk.Checkbutton(frame,text="Reverse following direction",variable=reverse).pack(anchor="w")
        note=tk.StringVar(master=win,value="This uses motion from the current shaft positions, at 1 pulse per tick and up to 5° per correction. Following ends on feedback loss or more than 45° of lag.")
        ttk.Label(frame,textvariable=note,wraplength=370,justify="left").pack(anchor="w",pady=8)
        def engage():
            if self.begin_follow(candidates[picker.current()],reverse.get()):win.destroy()
            else:note.set(app.message.get())
        ttk.Button(frame,text="Start following",command=engage).pack(side="left")
        ttk.Button(frame,text="Cancel",command=win.destroy).pack(side="right")

    def follow_source_available(self,leader):
        return (leader is not self and leader.app.native is leader and leader.app.controller_windows is self.app.controller_windows
                and leader.follow is None and not leader.close_pending and not leader.disable_pending
                and not (leader.future is not None and leader.kind in ("disable","Mode","Calibration","Restore calibration")))

    def begin_follow(self,leader,reverse=False):
        if self.app.native is not self or not self.available() or self.hold_active or self.velocity is not None:
            self.app.message.set("Wait for the follower to finish its current operation.")
            return False
        if not self.follow_source_available(leader):
            self.app.message.set("Select a connected leader that is operating independently.")
            return False
        try:
            position=PositionFollow(leader.live,self.live,reverse,time.monotonic())
            _,profile=self.pages.motion_values()
        except ValueError as exc:
            self.app.message.set(str(exc));return False
        self.follow=FollowLink(leader,leader.follow_generation,position,profile)
        self.initial_read_only=False;self.follow_stop_reason=""
        self.app.message.set("Following Controller {} from the current shaft positions.".format(leader.app.controller_number))
        self.controls()
        return True

    def end_follow(self,reason,stop=True):
        link=self.follow
        if link is None:return
        self.follow=None
        if not stop:return
        message="Following ended. "+reason.rstrip(".")+"."
        known_standalone=self.live is not None and self.live.get("owner")==0
        if not known_standalone and (link.position.pending is not None or (self.live and self.live["data"].get(25))):
            self.follow_stop_reason=message
            self.cancel.set();self.poll_cancel.set();self.hold_stop_pending=True
        self.app.message.set(message)
        self.controls()

    def advance_follow(self):
        link=self.follow
        if link is None:return
        leader=link.leader
        if not self.follow_source_available(leader) or leader.follow_generation!=link.generation:
            self.end_follow("Leader disconnected or changed state")
            return
        now=time.monotonic()
        try:correction=link.position.correction(leader.live,self.live,now)
        except ValueError as exc:
            self.end_follow(str(exc));return
        if correction is None or self.future is not None:return
        self.cancel.clear();self.auto_stop_sent=False
        link.position.dispatched(correction,now)
        client=self.client
        def work():
            if getattr(client,"shared_endpoint",None) is not None:
                client.verify_shared_adapter()
            link.position.send(client,correction,link.profile,self.cancel)
            return read_snapshot(client,cancel=self.cancel,monitor=True)
        self.schedule("Follow move",work)

    def can_stop_motion(self):
        if self.client is None or self.disable_pending or self.close_pending or self.hold_stop_pending:return False
        if self.follow:return True
        live=self.live
        if not live or not live.get("verified") or live.get("owner")!=1 or live["data"][0]!=2 or self.write_lock_reason():return False
        return bool(self.hold_active or self.velocity is not None or live["data"][25] or
            (self.future is not None and self.kind in ("Move","Absolute progress","Velocity","Hold jog","Raw torque")) or
            (self.pending_action and self.pending_action[0] in ("Move","Velocity","Hold jog","Raw torque")))
    def stop_motion(self):
        if not self.can_stop_motion():return
        if self.follow:
            self.end_follow("Stopped by operator")
            return
        self.hold_active=False;self.velocity=None;self.hold_stop_pending=True
        self.cancel.set();self.poll_cancel.set()
        self.pending_action=None
        self.controls()
        self.app.message.set("Stopping motion; native position hold will be verified.")
    def start_leased(self,selected,direction,hold=False):
        try:
            torque=selected==5;speed=int(self.app.torque.get() if torque else self.pages.speed.get())
            ticks=2000 if selected==3 else int(self.app.lease.get())
            if not 1<=ticks<=2000 or not 1<=speed<=(1000 if torque else 127):raise ValueError("Check native speed/demand and lease ticks")
        except ValueError as exc:self.app.message.set(str(exc));return False
        expected_direction=self.live["data"].get(5) if self.live and self.live.get("direction_capable") else None
        direction*=self.direction_factor()
        def work(c):
            if expected_direction is not None and c.query(5)!=expected_direction:raise ValueError("Direction changed; no move sent")
            native.leased_motion(c,speed,ticks,direction,torque,self.cancel)
            return (speed,direction) if selected==3 else None
        return self.action("Hold jog" if hold else "Velocity" if selected==3 else "Jog" if selected==4 else "Raw torque",work,"Apply experimental raw torque for the selected lease?" if torque else None)
    def start_calibration(self):
        self.action("Calibration",lambda c:native.start_calibration(c,self.cancel),"Run the native full-revolution calibration sweep and rewrite this board's LUT? Uncouple the shaft; the native sweep deliberately energizes it even with ordinary motion inhibited. Keep an independent power cutoff. No other settings will be written.")
    def read_knots(self):
        self.action("Read knots",lambda c:native.read_knots(c,self.cancel,self.progress))
    def restore_calibration(self,doc):
        return self.action("Restore calibration",lambda c:native.restore_knots(c,doc,self.cancel,self.progress),
            "Restore the saved encoder calibration to this exact motor/controller/magnet assembly? Output remains inhibited. Keep the previous backup and do not remove power during flash commitment. Cancellation before commitment preserves the old calibration.",True)
    def absolute_move(self):
        a=self.app
        if self.selected_motion()!=6:return
        if self.origin is None or self.position is None:
            a.message.set("Disable and set a local zero first.");return
        try:
            target=self.direction_factor()*units.command_counts(a.position.get(),a.motion_unit.get(),a.travel_per_rev.get())
        except ValueError as exc:a.message.set(str(exc));return
        # Fresh encoder read on the serial worker, rather than moving by a stale GUI sample.
        origin=self.origin
        expected_direction=self.live['data'].get(5) if self.live and self.live.get('direction_capable') else None
        try:speed,profile=self.pages.motion_values()
        except ValueError as exc:a.message.set(str(exc));return
        shared=bool(self.live and self.live.get("display_origin_capable"))
        def work(c):
            return execute_absolute_move(c,target,origin,expected_direction,speed,profile,self.cancel,read_snapshot,self.progress,
                                         lambda result,target:self.absolute_updates.put((result,target)),shared)
        self.action("Move",work)
    def units(self):
        a=self.app
        for var in a.metric_vars:var.set("—")
        demand,reference=drive_demand_display(self.live)
        a.metric_vars[4].set(demand);a.demand_reference.set(reference)
        if self.live is None:return
        if self.position is not None:
            try:a.metric_vars[0].set(position_text(self.direction_factor()*(self.position-(self.origin or 0)),a.display_unit.get(),a.travel_per_rev.get()))
            except ValueError as exc:a.unit_text.set(str(exc))
        if self.target is not None:
            try:a.metric_vars[1].set(position_text(self.direction_factor()*self.target,a.display_unit.get(),a.travel_per_rev.get()))
            except ValueError:pass
        if self.speed is not None:a.metric_vars[3].set("{:.1f} RPM".format(self.direction_factor()*self.speed*60/65536))
        if self.position is not None and self.live["data"][27] is not None:
            try:a.metric_vars[2].set(position_text(self.direction_factor()*signed32(self.live["data"][27]),a.display_unit.get(),a.travel_per_rev.get()))
            except ValueError:pass
    def render(self,result):
        self.lost_stationary_hold=False
        a=self.app
        if result.get('cal_busy'):
            if not self.cal_busy:self.follow_generation+=1
            self.pages.invalidate_trial('Calibration changed the reference')
            self.timing.clear();self.pages.planner.clear_confirmed_timing()
            self.vector_history.clear();self.vector_frozen=[]
            self.cal_busy=True;self.pages.knots=[];self.pages.draw_knots();self.live=None;self.previous=None;self.position=self.speed=None;self.origin=self.target=None
            self.failures=0;self.next_poll=time.monotonic()+.4
            ext=result['extension'];a.connection_text.set('CALIBRATING');a.setup_state.set('Native calibration in progress')
            a.connect_button.configure(text='Connected',state='disabled')
            if ext["cal_state"]>=6:
                a.workspace_status.set("Restoring calibration")
                a.setup_detail.set("Restore state {} · {} staged records · gates {}. Disable cancels staging; flash commitment cannot be rolled back.".format(ext["cal_state"],ext["cal_progress"],ext["gates"]))
            else:
                a.workspace_status.set("Calibrating: {}/400".format(ext["cal_progress"]))
                a.setup_detail.set('Sweep {}/400; gate bits {}. Disable cancels before commit; independent stop remains essential.'.format(ext['cal_progress'],ext['gates']))
            self.pages.encoder_info.set("Encoder readings suspended during calibration.")
            self.pages.stale_diagnostics("Readback paused during calibration.")
            self.pages.cal_info.set(a.setup_detail.get());self.pages.cal_progress.set(ext['cal_progress']);self.controls();self.units();self.graph();return
        was_cal=self.cal_busy;self.cal_busy=False
        data=result["data"]
        if self.kind=="poll":
            now=result["received"]
            if self.last_monitor_stamp is not None and 0<now-self.last_monitor_stamp<4:
                period=now-self.last_monitor_stamp
                self.monitor_period=period if self.monitor_period is None else .75*self.monitor_period+.25*period
            self.last_monitor_stamp=now
        else:self.last_monitor_stamp=None;self.monitor_period=None
        previous_mode=self.cached["data"][0] if self.cached else None
        previous_startup=bool(self.cached and native.startup_diagnostic(self.cached["data"][39]))
        previous_drive=self.cached["data"][24] if self.cached else None
        previous_owner=self.cached.get("owner") if self.cached else None
        previously_moving=bool(self.kind=="poll" and (self.velocity is not None or (self.cached and self.cached["data"].get(25))))
        changed=previous_mode is not None and previous_mode!=data[0]
        drive_changed=previous_drive is not None and previous_drive!=data[24]
        if drive_changed:
            # Native internal command reference is rebuilt on enable; the
            # separate 0x30 multi-turn encoder accumulator is not reset.
            # Keep the local zero, but never estimate speed across this edge.
            self.previous=None;self.target=None
            self.timing.end_segment()
        old_geometry=(self.full.get(11),self.full.get(3))
        direction_changed=bool(self.cached and result.get("direction_capable") and self.cached["data"].get(5)!=data.get(5))
        self.full.update(data);self.live=result;self.cached=result
        # Retain only rendered error lines across sessions, never live control data.
        a.last_native_errors=("Readback from {} at {}".format(self.device,native_readback_time(result)),*native_error_lines(result))
        if direction_changed:
            self.target=None;self.previous=None
            self.history.clear();self.frozen=[];self.vector_history.clear();self.vector_frozen=[];a.graph_paused.set(False)
        if result.get("verified") and not result.get("warnings") and not data[26]:self.recovery_attempted=False
        if self.kind in ("Enable","Mode") and result.get("verified") and result["owner"]==1 and not result["inhibit"]:self.enable_confirmed=True
        if old_geometry!=(self.full.get(11),self.full.get(3)) or not result.get("verified") or result.get("warnings") or result["storage"] or result["calibration"] or data[26] or data[34]:
            self.timing.clear();self.pages.planner.clear_confirmed_timing()
        if was_cal or changed or self.kind=="Mode":
            self.timing.clear();self.pages.planner.clear_confirmed_timing()
            self.origin=self.target=None;self.previous=None
            self.history.clear();self.frozen=[];self.vector_history.clear();self.vector_frozen=[];a.graph_paused.set(False)
        # An onboard mode change can reset the native reference and settings.
        # Never leave a previously captured baseline available for edits.
        if changed and len(data)!=len(FIELDS):
            self.pages.baseline=None
            self.first=True
        if self.kind in ("Hold jog","Velocity") and not self.cancel.is_set() and not self.hold_stop_pending:self.velocity=result.get("action_value")
        if self.velocity and (data[25]!=1 or result['inhibit'] or not data[24]):self.velocity=None
        self.failures=0
        # A continuous-motion lease is finite in native timer ticks. Avoid
        # an additional half-second idle delay after a potentially slow
        # serial snapshot. Never renew once control/feedback is uncertain.
        self.next_poll=time.monotonic()+.1
        owned=result["owner"]==1 or (result["owner"] is None and previous_owner==1)
        active=data[0]==2 and bool(data[25]) and owned
        if result.get("verified") and not data[25] and not result.get("warnings"):
            self.auto_stop_sent=False
        shutdown_confirmed=(result.get("verified") and result.get("inhibit")==1 and not data[24] and not data[25] and (result.get("extension") or {}).get("gates")==0) or uart_waiting_for_en(result)
        if (self.velocity is not None or active or (owned and previously_moving and not shutdown_confirmed)) and (direction_changed or not result.get("verified") or result.get("warnings") or
                not result.get("extension") or result["extension"]["gates"]!=3 or
                data[26] or data[34] or result["storage"] or result["calibration"]):
            self.request_motion_inhibit()
        # Only observe a continuous, Studio-owned UART velocity segment.
        # Use midpoint of the existing position query, not render time.
        if (self.velocity and result.get("verified") and not result.get("warnings") and
                result.get("pulse_stamp") is not None and data[0]==2 and data[25]==1 and
                data[24]==1 and data[30]==self.velocity[0] and not data[26] and
                not result["inhibit"] and result["owner"] and not self.cancel.is_set()):
            self.timing.observe(result["pulse_stamp"],data[28],*self.velocity)
        else:self.timing.end_segment()
        a.connection_text.set("CONNECTED" if result.get("verified") else "CONNECTED · READ ONLY")
        a.connect_button.configure(text="Connected",state="disabled")
        if result.get("warnings"):
            self.last_error="; ".join(result["warnings"])
            a.message.set("Connected; optional readback unavailable: "+result["warnings"][0])
        selected=MODE_LABELS.index(a.mode_choice.get()) if a.mode_choice.get() in MODE_LABELS else -1
        if self.first or changed or self.kind=="Mode" and min(selected,2)!=data[0]:
            a.mode_choice.set(MODE_LABELS[data[0]])
        if len(data)==len(FIELDS):self.first=False
        elif previous_startup and not native.startup_diagnostic(data[39]):self.first=True
        a.active_mode.set("Controller mode: "+MODE_LABELS[data[0]])
        faults=[]
        if data[26]:faults.append("Stall")
        if data[34]:faults.append("Encoder status "+str(data[34]))
        if result["calibration"]:faults.append("Calibration failed")
        if result["storage"]:faults.append("Flash/storage fault")
        if data[39]:faults.append(native.startup_diagnostic(data[39]) or "Startup state "+str(data[39]))
        a.setup_state.set(" / ".join(faults) if faults else "Output "+("enabled" if data[24] else "disabled (readback)"))
        a.setup_detail.set("PC inhibit: {} | Protection: {} | Stored OPEN Ma: {}".format("unknown" if result["inhibit"] is None else "active" if result["inhibit"] else "released","on" if data[7] else "off",str(data[4])+" raw" if data[4] is not None else "unavailable"))
        a.telemetry_text.set("Encoder status {} | LUT {} / {} / {} | ADC raw {} / {}".format(data[34],data[35],data[36],data[37],show(42,data[42]),show(43,data[43]))+(" | Monitor {:.1f} Hz".format(1/self.monitor_period) if self.monitor_period else "")+(" | {:.0f} ms read".format(1000*result["acquisition_seconds"]) if "acquisition_seconds" in result else "")+(" | Fast telemetry" if result.get("packed_monitor") else ""))
        if faults:state="FAULT / CHECK OUTPUT"
        elif not result.get("verified"):state="Read only / control unknown"
        elif data[25] and data[24]:state="Continuous rotation active" if self.velocity and not self.hold_active else "Moving (UART)"
        elif uart_hold_state(result,True):state="UART hold (readback)"
        elif data[24]:state="UART enable unverified" if data[0]==2 and result["owner"] else "Motor enabled"
        elif result["inhibit"]:state="Output inhibited"
        elif not result["owner"]:state="Monitoring standalone controller"
        elif uart_waiting_for_en(result):state="Armed / waiting for EN "+("L" if data[6]==0 else "H")
        else:state="Waiting for native EN / readiness"
        a.workspace_status.set(state)
        a.status_text.set(a.setup_state.get()+"\n"+a.setup_detail.get()+"\n"+a.telemetry_text.get())
        if self.kind=="Move":
            value=result["action_value"]
            if isinstance(value,AbsoluteMoveResult):
                self.target=value.target
                if value.settled is None:a.message.set("Requested target is within native pulse resolution; no movement command sent.")
                elif value.settled:a.message.set("Absolute target reached within tolerance (encoder readback).")
                else:a.message.set("Absolute move finished outside the settling tolerance. Check the position and following error.")
            else:
                _,count,self.target=value
                a.message.set("Native move accepted: "+str(count)+" pulses; physical position still monitored." if count else "Requested target is within native pulse resolution; no movement command sent.")
        elif self.kind in ("Hold jog","Jog","Velocity","Raw torque"):self.target=None
        sample=result["sample"];self.position=None;self.speed=None
        if data[0] and (data[34] or not all(data[i]==1 for i in (35,36,37)) or result["calibration"] or result["storage"]):
            # Invalid encoder/calibration makes a previously captured local
            # origin unsuitable for a subsequent absolute move.
            self.origin=self.target=None;self.previous=None
            sample=None
        stamp=result["received"]
        if sample is not None:
            stamp,raw=sample
            self.position=signed_delta48(raw,0)
            if result.get("display_origin_capable"):
                offset=result.get("display_origin")
                if offset is not None:
                    shared_origin=self.position-signed32((raw-offset)&0xffffffff)
                    if self.origin!=shared_origin or self.kind=="Set zero":
                        self.origin=shared_origin;self.target=None
                        self.history.clear();self.frozen=[];self.vector_history.clear();self.vector_frozen=[];a.graph_paused.set(False)
                else:
                    if self.origin is not None:
                        self.history.clear();self.frozen=[];self.vector_history.clear();self.vector_frozen=[];a.graph_paused.set(False)
                    self.origin=self.target=None
            if self.previous is not None and self.previous[2]==data[0]:
                dt=stamp-self.previous[0]
                if 0<dt<4:self.speed=signed_delta48(raw,self.previous[1])/dt
            self.previous=(stamp,raw,data[0])
        else:self.previous=None
        def raw(i):
            value=data.get(i)
            return signed32(value) if value is not None else None
        # Position is absolute native feedback; a host target exists only
        # for an explicitly accepted absolute command and local reference.
        target=None if self.origin is None or self.target is None else self.origin+self.target
        chart_position=self.position
        self.history.append((stamp-self.start_time,chart_position,raw(27) if self.position is not None else None,
                             self.speed,raw(32),raw(42),raw(43),data.get(44),target))
        self.vector_history.append((stamp-self.start_time,)+current_vector.sample(result))
        a.encoder_dial.delete("all")
        a.encoder_dial.create_oval(7,7,71,71,outline="#718198",width=2)
        if sample is not None:
            angle=(self.position%65536)*2*math.pi/65536
            a.encoder_dial.create_line(39,39,39+25*math.sin(angle),39-25*math.cos(angle),fill="#66bdf7",width=3)
        a.unit_text.set("Position is encoder feedback. "+("Shared zero not yet confirmed; showing native position. " if result.get("display_origin_capable") and self.origin is None else "")+"Speed is estimated from host samples; demand is relative to the PID limit, not measured load or current.")
        self.pages.render(result,self.kind)
        self.units();self.controls();self.graph(force=self.kind!="poll")
        # Schedule from completed rendering, not its start. Otherwise a
        # slow Tk redraw can consume the entire inter-poll window and
        # immediately queue a new worker before the UI can process clicks.
        # Keep an idle gap proportional to measured wire throughput. Never
        # shorten the client's per-request receive-turnaround guard.
        baud=getattr(getattr(self.client,"port",None),"baudrate",0)
        self.next_poll=time.monotonic()+monitor_gap(baud,result.get("acquisition_seconds",0),bool(self.velocity or active))
    def unknown(self,exc):
        self.follow_generation+=1
        self.end_follow("Follower link unknown",stop=False)
        # A read-only link loss after verified stationary Hold is distinct
        # from uncertainty after a write, active motion or a requested stop.
        self.lost_stationary_hold=bool(self.kind=="poll" and not self.disable_pending and not self.hold_stop_pending and not self.pending_action and not self.cal_busy and self.velocity is None and not self.hold_active and (self.lost_stationary_hold or disconnect_hold_ready(self.live)))
        # Explicitly mark a failed acquisition. Even a brief serial failure
        # must break the plotted line; it must not become a fictitious ramp
        # between the last good sample and the first recovered sample.
        stamp=time.monotonic()-self.start_time
        if self.history and any(v is not None for v in self.history[-1][1:]):
            self.history.append((max(stamp,self.history[-1][0]),)+(None,)*8)
        if self.vector_history:
            self.vector_history.append((max(stamp,self.vector_history[-1][0]),None,None))
        self.last_monitor_stamp=None;self.monitor_period=None
        a=self.app;self.last_error="{}: {}".format(type(exc).__name__,exc);detail="".join(traceback.format_exception(type(exc),exc,exc.__traceback__));a.last_connection_error="Port: {}\nBaud: {}\nAddress: {}\nOperation: {}\n{}".format(self.device,a.native_baud.get(),a.native_address.get(),self.kind,detail);self.live=None;self.previous=None;self.position=self.speed=None;self.velocity=None;self.origin=self.target=None;self.cancel.set()
        # A failed action may have changed persistent settings before the
        # acknowledgement was lost. A recovered link needs a complete fresh
        # baseline, not just the previous values plus live telemetry.
        self.first=True;self.pages.invalidate_settings_baseline()
        self.pages.invalidate_trial('Serial link became uncertain')
        self.pending_action=None
        self.timing.clear();self.pages.planner.clear_confirmed_timing()
        self.failures+=1;self.next_poll=time.monotonic()+min(2,.5*self.failures)
        a.last_native_attempt="{} / {} baud / address {} — {} failed: {}".format(self.device,a.native_baud.get(),a.native_address.get(),self.kind,exc)
        a.connection_text.set("SERIAL LINK UNKNOWN");a.setup_state.set("Controller state unknown")
        a.connect_button.configure(text="Reconnect",state="disabled" if self.close_pending else "normal")
        self.hold_active=False
        a.setup_detail.set("Use independent stop if necessary. "+str(exc))
        a.telemetry_text.set("No valid current snapshot.")
        self.pages.encoder_info.set("Encoder feedback unavailable — link unknown.")
        self.pages.stale_diagnostics("Serial link unknown.")
        a.workspace_status.set("LINK UNKNOWN")
        a.status_text.set(a.setup_state.get()+"\n"+a.setup_detail.get()+"\n"+a.telemetry_text.get())
        a.message.set(connection_hint(str(exc))+" "+str(exc)+" — Open Diagnostics → Copy active errors for details.")
        a.encoder_dial.delete("all");self.units();self.controls();self.graph()
    def request_motion_inhibit(self):
        # Only one automatic attempt per active episode. An explicit STOP
        # remains available even if the automatic attempt was unconfirmed.
        self.end_follow("Follower output inhibited",stop=False)
        self.follow_stop_reason=""
        self.velocity=None;self.cancel.set();self.hold_active=False;self.hold_stop_pending=False
        if not self.auto_stop_sent:
            self.auto_stop_sent=True;self.disable_pending=True
    def disable(self):
        if self.client is None or self.close_pending:
            self.app.message.set("No active controller serial session. Use independent hardware stop.");return
        if self.live and native.startup_diagnostic(self.live["data"][39]):
            self.app.message.set("Startup accepts diagnostic reads. Use independent power cutoff for an immediate stop.");return
        self.end_follow("Follower disabled",stop=False)
        self.follow_stop_reason=""
        self.initial_read_only=False;self.lost_stationary_hold=False
        self.cancel.set();self.poll_cancel.set();self.pending_action=None
        self.velocity=None;self.hold_active=False;self.hold_stop_pending=False;self.disable_pending=True
        self.controls()
        self.app.message.set("Disable queued after current serial transaction. Use independent stop for immediate cutoff.")
    def reconnect(self):
        if self.future is not None and self.kind=="open":return
        if self.live is not None:
            self.app.message.set("Already connected to native controller.");return
        if self.client is not None and self.future is None and not self.close_pending and not self.disable_pending and self.cached is None:
            self.cancel.clear();self.failures=0
            self.app.connection_text.set("CONNECTING");self.app.connect_button.configure(text="Connecting…",state="disabled")
            self.schedule("open",self.open_readonly);return
        # Reconnect uses the same confirmed shutdown path as disconnect;
        # it cannot skip a pending Disable or silently close an owned session.
        self.disconnect(reopening=True)
        if self.close_pending:self.reopen=True
    def can_leave_lost_hold(self):
        return (self.lost_stationary_hold and self.live is None and disconnect_hold_ready(self.cached)
                and not self.disable_pending and not self.hold_stop_pending and not self.pending_action
                and not self.cal_busy and self.velocity is None and not self.hold_active
                and (self.future is None or self.kind=="poll"))
    def disconnect(self,exit_app=False,reopening=False):
        if self.close_pending:
            # X during a queued disconnect/reconnect must still exit.
            if exit_app:self.exit_app=True;self.reopen=False
            return
        # A connection that has only read data can be cancelled without
        # motor commands or waiting for another full snapshot.
        if self.cached is None and self.initial_read_only and not self.disable_pending:
            self.cancel.set();self.poll_cancel.set();self.pending_action=None
            self.exit_app=exit_app;self.close_pending=True;self.reopen=False
            self.app.connect_button.configure(text="Closing…",state="disabled")
            self.app.message.set("Closing serial connection…")
            return
        # Reconnect retains this page instance and its drafts. Ordinary
        # disconnect/exit destroys it, so require explicit discard.
        if not reopening:
            unsaved=self.pages.unsaved_sections()
            if unsaved and not messagebox.askyesno("Unsaved settings","Unsaved settings in {}. Discard these editor values and disconnect? Disable remains available.".format(", ".join(unsaved)),parent=self.app.root):return
        # Explicitly stop a PC-owned active session before closing its port.
        # A read-only connection to standalone factory operation must never
        # silently take ownership, stop external STEP/DIR, or write settings.
        known=self.live or self.cached
        owned=bool(known and known["owner"])
        active=bool(self.live is None or self.cal_busy or (self.future is not None and self.kind!="poll") or
                    (known and (not known["inhibit"] or known["data"][24] or known["data"][25])))
        disabling=self.future is not None and self.kind=="disable"
        preserve_hold=bool(not reopening and not self.disable_pending and not disabling and not self.cal_busy and (self.future is None or self.kind=='poll') and disconnect_hold_ready(self.live))
        leave_unknown=bool(not reopening and self.can_leave_lost_hold())
        stop_first=self.disable_pending or disabling or (owned and active and not preserve_hold and not leave_unknown)
        if self.client is not None:
            if preserve_hold:
                if not messagebox.askyesno("Disconnect","Leave the stationary motor energized in Hold mode after disconnecting? Use independent motor power removal if needed.",parent=self.app.root):return
            elif leave_unknown:
                if not messagebox.askyesno("UART unavailable","Last verified state was stationary Hold. Current motor state cannot be verified. Close the serial connection without sending motor commands? Use independent power removal if needed.",default="no",parent=self.app.root):return
            elif stop_first:
                if not messagebox.askyesno("Disconnect","Disable motor output, verify shutdown, then disconnect?",parent=self.app.root):return
            elif (self.live is None or self.live["data"][24]) and not (self.cached is None and self.initial_read_only):
                if not messagebox.askyesno("Disconnect controller","Standalone motor operation may continue. Disconnect without taking control?",parent=self.app.root):return
        # Tk confirmation dialogs run a nested event loop. An in-flight
        # action can acquire ownership or start motion while the dialog is
        # displayed. Re-evaluate before closing rather than using stale consent.
        known=self.live or self.cached
        owned=bool(known and known.get("owner")==1)
        active=bool(self.live is None or self.cal_busy or (self.future is not None and self.kind!="poll") or
                    (known and (not known["inhibit"] or known["data"][24] or known["data"][25])))
        disabling=self.future is not None and self.kind=="disable"
        preserve_hold=bool(preserve_hold and not self.disable_pending and not disabling and not self.cal_busy and (self.future is None or self.kind=="poll") and disconnect_hold_ready(self.live))
        leave_unknown=bool(leave_unknown and self.can_leave_lost_hold())
        if not stop_first and not preserve_hold and not leave_unknown and (self.disable_pending or disabling or (owned and active)):
            self.app.message.set("Controller state changed during confirmation. Retry disconnect to verify shutdown.")
            return
        self.cancel.set();self.poll_cancel.set();self.pending_action=None
        self.end_follow("Follower disconnected",stop=False)
        self.velocity=None;self.hold_active=False;self.hold_stop_pending=False;self.exit_app=exit_app;self.close_pending=True;self.reopen=False;self.close_hold_pending=preserve_hold
        self.app.connect_button.configure(text="Closing…",state="disabled")
        self.app.message.set("Closing serial connection…")
        if stop_first and self.client is not None and not disabling:
            self.disable_pending=True
            self.app.message.set("Disabling output before disconnect. Independent stop remains available.")
        self.controls()
    def pump(self):
        self.render_progress()
        latest=None
        while True:
            try:latest=self.absolute_updates.get_nowait()
            except Empty:break
        if latest is not None and self.future is not None and self.kind=="Move" and not self.cancel.is_set():
            result,target=latest
            self.kind="Absolute progress";self.target=target
            try:self.render(result)
            finally:self.kind="Move"
            self.controls()
        if self.future is not None:
            if not self.future.done():
                self.advance_follow();return
            f=self.future;kind=self.kind;self.future=None
            if kind not in ("poll","Follow move"):
                self.app.operation_bar.stop();self.app.operation_bar.pack_forget();self.app.operation_label.pack_forget()
            try:
                result=f.result()
                if kind=="disconnect hold":
                    self.app.message.set("Stationary UART hold confirmed; closing connection without disabling output.")
                if kind=="close":
                    if self.reopen:
                        self.close_pending=False;self.reopen=False;self.start();return
                    self.finish();return
                if kind=="manual-read":
                    self.app.message.set(result);self.pages.diagnostic_result.set(result);self.controls()
                    if self.live is None:self.failures=0;self.first=True
                    self.next_poll=time.monotonic()+.1
                else:
                    if kind=="UART transport":self.sync_transport()
                    if kind=="Mode":self.velocity=None;self.hold_active=False
                    self.render(result)
                if kind=="open":
                    self.app.last_native_attempt="{} / {} baud / address {} — {}".format(self.device,self.app.native_baud.get(),self.app.native_address.get(),"connected" if result.get("verified") else "connected; read-only status")
                    if not result.get("warnings"):self.app.message.set("Connected to controller. No writes sent.")
                if kind=="disable":self.app.message.set("Output inhibit confirmed by native readback.")
                elif kind=="Hold release":
                    reason=result.get("hold_release_disabled")
                    if result.get("hold_release_standalone"):message="Controller returned to standalone control."
                    else:message="Normal release unavailable; output disabled: "+reason if reason else "Motion stopped; position loop enabled (controller readback)."
                    self.app.message.set((self.follow_stop_reason+" " if self.follow_stop_reason else "")+message)
                    self.follow_stop_reason=""
                elif kind=="Diagnostic read":self.app.message.set(result["action_value"])
                elif kind in ("Read knots","Restore calibration") and result.get("calibration_read_error"):self.app.message.set(result["calibration_read_error"])
                elif kind=="Restore calibration":self.app.message.set("Calibration restored and all 200 committed records verified; motor disabled.")
                elif kind=="Calibration" and result.get("cal_busy"):self.app.message.set("Native calibration started; progress shown on Calibration page.")
                elif kind=="Mode" and result.get("mode_hold_note"):self.app.message.set(result["mode_hold_note"])
                elif kind=="Enable" and result.get("enable_hold_note"):self.app.message.set(result["enable_hold_note"])
                elif kind=="Enable" and not result.get("action_value"):self.app.message.set("UART armed; waiting for physical EN input." if uart_waiting_for_en(result) else "PC inhibit released; motor not enabled. Check native EN input and drive status.")
                elif kind not in ("open","poll","Move","Follow move","manual-read","Review PID gains") and not kind.startswith("Capture "):self.app.message.set(kind+" completed; native readback refreshed.")
            except ModePreflightError as exc:
                self.app.message.set("Mode change blocked: "+str(exc))
                self.next_poll=0
                self.controls()
            except SharedUARTBusy as exc:
                self.app.message.set(str(exc))
                self.next_poll=0
                self.controls()
            except (SnapshotCancelled,native.MotionCancelled) as exc:
                expected_stop=self.hold_stop_pending or self.disable_pending or self.close_pending
                if kind=="Follow move" and isinstance(exc,native.MotionCancelled) and self.follow is not None:
                    self.follow.position.pending=None  # Admission ended before sending the increment.
                    self.end_follow("Encoder feedback expired before transmission")
                elif not expected_stop and (kind!="poll" or not self.pending_action):
                    self.unknown(exc)
            except Exception as exc:
                # A write acknowledgement may be lost after motion starts.
                # Attempt one inhibit for an owned motion/enable failure;
                # do not retry the original command or disturb read-only
                # standalone operation. A failed Disable is not retried.
                was_owned=kind=="Mode" or bool(self.cached and self.cached.get("owner")==1)
                # A finite jog may still be running when a subsequent
                # read fails. Unlike continuous velocity it has no lease.
                # An owned active motion or calibration gets one inhibit,
                # never a retransmitted move or a standalone stop.
                cached_active=bool(self.live and self.live.get("data",{}).get(25))
                motion_failed=(kind in ("Hold jog","Velocity","Jog","Raw torque","Move","Follow move","Mode","Enable","Calibration","PID trial","Performance test") or
                               bool(self.follow and self.follow.position.pending is not None) or
                               self.velocity is not None or cached_active or (self.cal_busy and self.failures==0))
                if kind in ("disable","Hold release"):motion_failed=False # release worker already attempted verified Disable
                if kind=="UART transport":self.sync_transport()
                self.unknown(exc)
                if kind=="manual-read":self.pages.diagnostic_result.set("Read failed: "+str(exc))
                if was_owned and motion_failed and not self.close_pending:
                    self.request_motion_inhibit()
                if kind=="disconnect hold":
                    self.disable_pending=True
                    self.app.message.set("Hold could not be verified; disabling output before closing.")
                if kind=="close":
                    self.finish();return
                if kind=="open":self.app.message.set(connection_hint(str(exc))+" "+str(exc)+" — Open Diagnostics → Copy active errors.")
                # One fresh handle for an initial read-only probe that failed
                # on an open port. Do not retry writes, change mode, or scan
                # other ports/addresses. Never abandon pending shutdown.
                if (kind=="open" and self.client is not None and self.cached is None
                        and self.initial_read_only and not self.close_pending and not self.disable_pending
                        and not self.readonly_reopen_used):
                    self.readonly_reopen_used=True
                    self.cancel.clear()
                    self.app.connection_text.set("CONNECTING")
                    self.app.connect_button.configure(text="Connecting…",state="disabled")
                    self.app.message.set("Reopening selected serial port for read-only recovery.")
                    self.schedule("open",self.open_readonly);return
                # Opening a nonexistent/busy port never established a session.
                # Release the UI immediately. For an open handle, allow the
                # existing bounded read retries (startup/calibration may take
                # time), then close only a never-controlled, read-only session.
                if not self.close_pending and self.cached is None and self.initial_read_only and not self.disable_pending and (
                        (kind=="open" and self.client is None) or (kind in ("open","poll") and self.failures>=3)):
                    self.initial_connection_error=connection_hint(str(exc))+" "+str(exc)+" — Open Diagnostics → Copy active errors or select a port and try again."
                    self.close_pending=True;self.reopen=False
                    self.app.connect_button.configure(text="Connecting…",state="disabled")
                if kind=="disable" and self.close_pending:
                    # A broken cable or powered-off board cannot acknowledge.
                    # Do not trap the operator in an unusable COM session.
                    # The operator must explicitly confirm independent power
                    # removal; this is NOT a verified motor shutdown.
                    close_anyway=messagebox.askyesno(
                        "Shutdown not confirmed",
                        "The controller did not confirm output shutdown. Use independent hardware power removal. Have you independently removed motor power, and do you want to close this serial connection anyway?",
                        default="no",parent=self.app.root)
                    if not close_anyway:
                        self.close_pending=False;self.exit_app=False;self.reopen=False
                        self.app.message.set("Shutdown not confirmed; disconnect cancelled. Use independent stop and retry Disable.")
                        self.app.connect_button.configure(text="Reconnect",state="normal")
                        self.controls();return
                    self.app.message.set("Closing serial connection after operator-confirmed power removal; motor shutdown not verified.")
                    self.disable_pending=False
        # A queued explicit shutdown takes priority over port closure.
        if self.client is not None and self.disable_pending:
            self.disable_pending=False;self.hold_stop_pending=False;self.pending_action=None;self.close_hold_pending=False
            refresh_baseline=self.first or self.pages.baseline is None or self.pages.system_baseline is None
            def stop():
                # During calibration the logical drive flag remains zero even
                # while the sweep gates are open. Check physical gate bits too.
                self.client.stop_disable()
                return confirm_shutdown(self.client,read_snapshot(self.client,full=refresh_baseline))
            self.schedule("disable",stop);return
        if self.close_pending:
            self.pending_action=None
            if self.close_hold_pending:
                self.close_hold_pending=False
                def verify_hold():
                    result=read_snapshot(self.client)
                    if not disconnect_hold_ready(result) or self.client.exchange(0x8d,[0xf0],4)!=0:
                        raise IOError("Stationary Hold state not confirmed")
                    return result
                self.schedule("disconnect hold",verify_hold);return
            def close():
                c=self.client;self.client=None
                if c is not None:close_controller(c)
            self.schedule("close",close);return
        if self.client is None:return
        if self.hold_stop_pending:
            self.hold_stop_pending=False;self.pending_action=None
            ending_follow=bool(self.follow_stop_reason)
            def stop_hold():
                try:
                    if ending_follow and self.client.exchange(0x8d,[0xfb],4)==0:
                        result=read_snapshot(self.client)
                        result["hold_release_standalone"]=True
                        return result
                    native.stop_hold(self.client)
                    result=read_snapshot(self.client)
                    if not uart_hold_state(result,True):
                        raise IOError("Healthy position hold not confirmed")
                    return result
                except (IOError,ValueError) as exc:
                    # Legacy firmware, lost ACK, expiry or fault: fail closed.
                    self.client.stop_disable()
                    result=confirm_shutdown(self.client,read_snapshot(self.client))
                    result["hold_release_disabled"]=str(exc)
                    return result
            self.schedule("Hold release",stop_hold);self.controls();return
        if self.pending_action is not None:
            kind,fn,full=self.pending_action;self.pending_action=None
            if self.cal_busy or (kind!="manual-read" and (self.live is None or
                    (kind not in ("Read settings","Diagnostic read") and (not self.live.get("verified") or self.write_lock_reason())))):
                self.app.message.set(kind+" cancelled: controller state changed.");self.controls();return
            self.run_action(kind,fn,full);return
        self.advance_follow()
        if self.future is not None or self.hold_stop_pending:return
        if self.pages.stall_recovery.get()=="Clear isolated stall once" and not self.recovery_attempted and stall_recovery_ready(self.live) and self.available():
            self.recovery_attempted=True
            def recover(c):
                # Fresh readback at dispatch; never acknowledge stale faults.
                result=read_snapshot(c,cancel=self.cancel)
                if not stall_recovery_ready(result):raise ValueError("Stall recovery conditions changed")
                c.disabled()
                if self.cancel.is_set():raise SnapshotCancelled("Stall recovery cancelled")
                c.acknowledge_stall()
                c.disabled()
            self.run_action("Stall recovery",recover,False);return
        if time.monotonic()>=self.next_poll and self.failures<3:
            velocity=self.velocity
            self.cancel.clear();self.poll_cancel.clear()
            refresh_settings=time.monotonic()>=self.settings_poll_at
            full=self.cal_busy or self.first
            active_motion=bool(self.live and self.live["data"].get(25))
            settings_cache=None if refresh_settings or velocity is not None or active_motion or full else dict(self.full)
            progress_cache=None if refresh_settings or full or not self.live else self.live.get("extension")
            if refresh_settings:self.settings_poll_at=time.monotonic()+1.0
            def poll():
                if velocity is not None:
                    client=self.client
                    if getattr(client,"shared_endpoint",None) is not None:
                        client.serial_priority=LEASE
                        try:native.renew(client,*velocity,self.cancel)
                        finally:client.serial_priority=NORMAL
                    else:native.renew(client,*velocity,self.cancel)
                return read_snapshot(self.client,full=full,cancel=self.poll_cancel,settings_cache=settings_cache,monitor=True,progress_cache=progress_cache)
            self.schedule("poll",poll)
    def finish(self):
        a=self.app
        if self.follow_dialog is not None and self.follow_dialog.winfo_exists():self.follow_dialog.destroy()
        # The serial close has completed on the worker. Exit directly;
        # rebuilding the disconnected dashboard is unnecessary on exit and
        # can run widget callbacks after their native controls are destroyed.
        if self.exit_app:
            try:a.save_ui_preferences()
            except (OSError,ValueError,tk.TclError):pass
            finally:
                a.native=None;a.closing=True
            return
        try:a.save_ui_preferences()
        except OSError as exc:a.message.set("Preferences not saved: "+str(exc))
        a.graph.unbind("<Motion>");a.graph.unbind("<Leave>")
        a.dashboard_stop.configure(command=a.disable,style="Stop.TButton");self.pages.close();a.native=None
        a.mode_picker.configure(values=__import__("studio.presentation",fromlist=["MODE_LABELS"]).MODE_LABELS)
        a.apply_mode_button.configure(text="Apply mode")
        a.save_mode_button.pack(side="left",padx=4,after=a.apply_mode_button)
        a.increment_picker.configure(values=("Hold","1","5","10","25","50","100","200"))
        a.native_report_button.pack_forget();a.native_save_button.pack_forget()
        a.on_disconnected(None);a.native_disconnected_ui()
        if self.initial_connection_error:
            # Preserve the operator's explicit port selection on failure.
            a.message.set(self.initial_connection_error)
        else:a.message.set("Disconnected; motor state not inferred.")
    def graph(self,force=True):
        a=self.app
        now=time.monotonic()
        if not force and (a.graph_paused.get() or now<self.graph_draw_at):return
        self.graph_draw_at=now+.1
        history=self.frozen if a.graph_paused.get() else list(self.history)
        vectors=self.vector_frozen if a.graph_paused.get() else list(self.vector_history)
        origin=self.frozen_origin if a.graph_paused.get() else self.origin
        view=a.graph_view.get()
        context=(view,a.display_unit.get() if view in ("Position","Error") else None,
                 a.travel_per_rev.get() if view in ("Position","Error") and a.display_unit.get() in ("Millimeters","Inches") else None)
        if a.graph_scale_context is not None and context!=a.graph_scale_context and a.graph_scale.get() in ("Manual range","Minimum span"):
            a.graph_scale.set("Auto")
        a.graph_scale_context=context
        self.pages.update_graph_controls()
        suffix=(" · frozen" if a.graph_paused.get() else "")+(" · stale" if self.live is None else "")
        def draw_error(cv,exc):
            a.log_ui_exception(type(exc),exc,exc.__traceback__)
            cv.trace_view=None;cv.vector_view=None;cv.delete("all")
            cv.create_text(12,12,text="Graph unavailable: "+str(exc),anchor="nw",fill="#b4c0ce")
        def draw(cv,rows,series,label,seconds,scale,span,lower,upper):
            if not cv.winfo_ismapped():return
            try:
                native_graph.draw(cv,rows,series,label,seconds,scale,span=span,lower=lower,upper=upper)
            except Exception as exc:draw_error(cv,exc)
        def draw_vector(cv,caption,stats,seconds):
            opt=self.pages.graph_options[current_vector.VIEW]
            rows=current_vector.window(vectors,seconds)
            label,details=current_vector.readout(rows)
            caption.set(label+suffix)
            if stats is not None:stats.set(details)
            if cv.winfo_ismapped():
                try:current_vector.draw(cv,rows,opt["vector_scale"].get(),opt["radius"].get(),opt["trail"].get(),opt["rings"].get(),live=self.live is not None or a.graph_paused.get())
                except Exception as exc:draw_error(cv,exc)
        seconds=int(a.graph_range.get().split()[0])
        if view==current_vector.VIEW:
            draw_vector(a.graph,a.graph_caption,None,seconds)
        else:
            try:
                rows,series,label=native_graph.window(history,seconds,view,a.display_unit.get(),a.travel_per_rev.get(),origin,self.direction_factor())
            except ValueError as exc:rows,series,label=[],[],str(exc)
            a.graph_caption.set(native_graph.caption(rows,series,label)+suffix)
            draw(a.graph,rows,series,label,seconds,a.graph_scale.get(),a.graph_span.get(),a.graph_lower.get(),a.graph_upper.get())
        for name,cv,caption,stats in self.pages.graph_targets():
            opt=self.pages.graph_options[name]
            seconds=int(opt["range"].get().split()[0])
            if name==current_vector.VIEW:
                draw_vector(cv,caption,stats,seconds)
                continue
            try:r,v,l=native_graph.window(history,seconds,name,opt["unit"].get(),a.travel_per_rev.get(),origin,self.direction_factor())
            except ValueError as exc:r,v,l=[],[],str(exc)
            caption.set(native_graph.caption(r,v,l)+suffix)
            stats.set(native_graph.statistics_text(v))
            draw(cv,r,v,l,seconds,opt["scale"].get(),opt["span"].get(),opt["lower"].get(),opt["upper"].get())
    def freeze(self):
        if self.app.graph_paused.get():
            self.frozen=list(self.history);self.frozen_origin=self.origin;self.vector_frozen=list(self.vector_history)
        else:self.frozen=[];self.frozen_origin=None;self.vector_frozen=[]
        self.graph()
    def clear(self):
        self.history.clear();self.frozen=[];self.vector_history.clear();self.vector_frozen=[];self.frozen_origin=None;self.previous=None
        self.app.graph_paused.set(False);self.graph()
    def report(self,save=False):
        a=self.app
        lines=["OpenSERVO42C Studio", "Local firmware package build: "+package_build_info(), "Controller protocol: "+str(getattr(self.client,"interface","not identified"))+" / extensions "+str(bool(self.cached and self.cached.get("extension"))),"Port: "+str(self.device)+" / "+str(getattr(getattr(self.client,"port",None),"baudrate","unknown"))+" baud / address "+format(getattr(self.client,"address",0xe0),"02X"),"Connection: "+a.connection_text.get(),"Last error: "+(self.last_error or "none"),"Initial full settings plus latest monitor (not a synchronized snapshot):"]
        lines.extend(FIELDS[i]+": "+show(i,v) for i,v in sorted(self.full.items()))
        if self.cached:
            lines.append("Latest acquisition: {} monitored transactions; {:.1f} ms; cached diagnostic fields: {}".format(self.cached.get("transactions","unknown"),1000*self.cached.get("acquisition_seconds",0),", ".join(FIELDS[i] for i in self.cached.get("cached_fields",())) or "none"))
            lines.append("Measured monitor cadence: "+("{:.2f} Hz".format(1/self.monitor_period) if self.monitor_period else "not available"))
            lines.extend(("PC inhibit: "+str(self.cached["inhibit"]),"Storage fault: "+str(self.cached["storage"]),"Calibration fault: "+str(self.cached["calibration"]),"Raw encoder (cached 14-bit): "+str(self.cached.get("raw_encoder")),"Display origin (low 32 bits): "+str(self.cached.get("display_origin"))))
        if hasattr(self.pages,"current_reference"):
            lines.extend(("", "Last explicit electrical reference capture (may be stale):",self.pages.current_reference.get()))
        if self.client is not None and hasattr(self.client,"traffic_text"):
            lines.extend(("", "Recent native writes and errors (bounded history):",self.client.traffic_text(),
                          "", "Last 40 raw traffic records:", "\n".join(self.client.traffic_text(True).splitlines()[-40:])))
        report="\n".join(lines)
        if save:
            path=filedialog.asksaveasfilename(parent=a.root,defaultextension=".txt",initialfile="OpenSERVO42C-report.txt",filetypes=[("Text","*.txt")])
            if path:
                try:
                    with open(path,"w",encoding="utf-8") as f:f.write(report+"\n")
                except OSError as exc:a.message.set(str(exc));return
            else:return
        else:a.root.clipboard_clear();a.root.clipboard_append(report)
        a.message.set("Cached native controller report "+("saved." if save else "copied."))
    def export(self):
        path=filedialog.asksaveasfilename(parent=self.app.root,defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                with open(path,"w",newline="",encoding="utf-8") as f:
                    writer=csv.writer(f);writer.writerow(native_graph.CSV_FIELDS);writer.writerows(self.history)
            except OSError as exc:self.app.message.set(str(exc))


def connection_hint(error):
    detail=error.lower()
    if "permission" in detail or "access is denied" in detail or "could not open port" in detail:
        return "Cannot open serial port. Check the selected COM port and close other serial applications."
    if "checksum" in detail or "echo mismatch" in detail:
        return "Serial data corrupt or echoed incorrectly. Check baud, common ground, TX/RX and adapter signal levels."
    if "does not support shared adapter mode" in detail:
        return "Shared adapter connection blocked."
    if "reply address" in detail or "mode/address" in detail:
        return "Unexpected controller address or reply. Verify the OLED UART address and check for duplicate addresses on a shared port."
    if "no bytes" in detail or "timeout" in detail or "reply bytes" in detail:
        return "Controller reply missing or incomplete. Check power, completed startup/calibration, UART baud/address and wiring."
    return "Controller request failed: "+error+". No command automatically retried."

def signed32(value):
    return value-(1<<32) if value&(1<<31) else value
