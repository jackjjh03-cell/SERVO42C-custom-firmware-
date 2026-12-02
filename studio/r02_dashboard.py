"""Stage 1: native R02 telemetry in the existing full Studio dashboard.

No independent MOTOR requests, automatic output writes, or invented monitor
fields. Worker owns the serial handle; Tk owns presentation. Keep the pinned
application unmodified until the native communication path is tested.
"""
import csv
import time
import math
from collections import deque
from tkinter import filedialog, messagebox
from tools.factory_core.factory_studio import FactoryClient, FIELDS, show, signed_delta48
from . import units

BASELINE = "5bbc5fc39a96fe07eeede938b9c59022ec342dda"
LIVE_FIELDS = (0,4,7,19,24,25,26,27,31,32,33,34,35,36,37,39,42,43,44)
FLAG_FIELDS = (7,24,26,31,35)
MODE_LABELS = ("OPEN · Step/Dir","FOC · Step/Dir","UART · Position")


def open_r02(device):
    import serial
    port=serial.Serial(port=None,baudrate=115200,timeout=.5,write_timeout=.5)
    try:
        port.dtr=False;port.rts=False;port.port=device;port.open()
        client=FactoryClient(port)
        client.identify()
        if client.abi!=0x00010004:
            raise IOError("Use the pinned R02 baseline, native ABI 4; no independent MOTOR commands were sent.")
        return client
    except Exception:
        port.close()
        raise


def read_snapshot(client,full=False):
    if client.abi!=0x00010004:raise IOError("Native R02 ABI 4 required")
    data=dict(enumerate(client.report())) if full else {i:client.query(i) for i in LIVE_FIELDS}
    inhibit=client.exchange(0x8d,[0xfc],4)
    storage=client.exchange(0x8d,[0xf2],4)
    calibration=client.calibration_fault()
    if data[0] not in (0,1,2) or any(data[i] not in (0,1) for i in FLAG_FIELDS) or inhibit not in (0,1) or storage not in (0,1) or calibration not in (True,False):
        raise IOError("Invalid R02 native readback")
    sample=client.encoder_sample(data[0])
    if client.query(0)!=data[0] or client.query(24)!=data[24]:
        raise IOError("Native mode/output changed during snapshot; read again")
    return {"data":data,"inhibit":inhibit,"storage":storage,"calibration":calibration,"sample":sample,"received":time.monotonic()}


def position_text(count,unit,lead):
    factor=units.scale(unit,lead)
    return "{:,.0f} ct".format(count) if unit=="Counts" else "{:,.3f} {}".format(count*factor,{"Degrees":"°","Revolutions":"rev","Millimeters":"mm","Inches":"in"}[unit])


class NativeDashboard:
    def __init__(self,app,device,opener):
        self.app=app;self.device=device;self.opener=opener
        self.client=None;self.future=None;self.kind=None
        self.live=None;self.cached=None;self.full={};self.last_error=""
        self.disable_pending=False;self.close_pending=False;self.reopen=False;self.exit_app=False
        self.next_poll=0;self.failures=0
        self.previous=None;self.position=None;self.speed=None
        self.history=deque(maxlen=1200);self.frozen=[]
        self.start_time=time.monotonic()
    def schedule(self,kind,work):
        assert self.future is None
        self.kind=kind;self.future=self.app.worker.submit(work)
    def start(self):
        a=self.app
        a.snapshot=None;a.clear_history();a.graph_paused.set(False)
        a.navigate_workspace("Dashboard");self.controls()
        a.native_report_button.pack(side="left",padx=4);a.native_save_button.pack(side="left",padx=4)
        a.connection_text.set("CONNECTING R02")
        a.message.set("Native R02 identification and readback — no motion or setting writes.")
        def work():
            c=self.opener(self.device)
            try:
                result=read_snapshot(c,True)
            except Exception:
                c.port.close();raise
            self.client=c
            return result
        self.schedule("open",work)
    def controls(self):
        a=self.app
        for b in (a.mode_picker,a.apply_mode_button,a.save_mode_button,a.dashboard_enable,a.dashboard_reverse,a.dashboard_forward,a.zero_button,a.arm_button,a.motor_current_picker):
            b.configure(state="disabled")
        for panel in a.motion_panels.values():panel.grid_remove()
        for buttons in a.motion_buttons.values():
            for b in buttons:b.configure(state="disabled")
        a.increment_row.pack_forget()
        a.dashboard_stop.configure(state="normal" if self.client is not None and not self.close_pending else "disabled")
        for name,b in a.workspace_buttons.items():
            b.configure(state="normal" if name=="Dashboard" else "disabled")
        a.dashboard_hint.set("R02 stage 1: monitoring and explicit Disable. Other Studio functions are retained; native migration pending.")
    def units(self):
        a=self.app
        for var in a.metric_vars:var.set("—")
        if self.live is None:return
        if self.position is not None:
            try:a.metric_vars[0].set(position_text(self.position,a.display_unit.get(),a.travel_per_rev.get()))
            except ValueError as exc:a.unit_text.set(str(exc))
        if self.speed is not None:a.metric_vars[3].set("{:.1f} RPM".format(self.speed*60/65536))
        if self.position is not None:a.metric_vars[2].set(position_text(signed32(self.live["data"][27]),"Counts",""))
    def render(self,result):
        a=self.app;data=result["data"];self.full.update(data);self.live=result;self.cached=result
        self.failures=0;self.next_poll=time.monotonic()+.5
        a.connection_text.set("CONNECTED · R02 ABI 4")
        a.mode_choice.set(MODE_LABELS[data[0]]);a.active_mode.set("Controller mode: "+MODE_LABELS[data[0]])
        faults=[]
        if data[26]:faults.append("Stall")
        if data[34]:faults.append("Encoder status "+str(data[34]))
        if result["calibration"]:faults.append("Calibration failed")
        if result["storage"]:faults.append("Flash/storage fault")
        if data[39]:faults.append("Startup state "+str(data[39]))
        a.setup_state.set(" / ".join(faults) if faults else "Output "+("enabled" if data[24] else "disabled (readback)"))
        a.setup_detail.set("PC inhibit: {} | Protection: {} | Current command: {} raw".format("active" if result["inhibit"] else "released","on" if data[7] else "off",data[4]))
        a.telemetry_text.set("Encoder status {} | LUT {} / {} / {} | ADC feedback raw {} / {}".format(data[34],data[35],data[36],data[37],show(42,data[42]),show(43,data[43])))
        a.workspace_status.set("FAULT / CHECK OUTPUT" if faults else "Motor energized" if data[24] else "Output disabled")
        a.status_text.set(a.setup_state.get()+"\n"+a.setup_detail.get()+"\n"+a.telemetry_text.get())
        sample=result["sample"];self.position=None;self.speed=None
        if sample is not None:
            stamp,raw=sample
            self.position=signed_delta48(raw,0)
            if self.previous is not None and self.previous[2]==data[0]:
                dt=stamp-self.previous[0]
                if 0<dt<4:self.speed=signed_delta48(raw,self.previous[1])/dt
            self.previous=(stamp,raw,data[0])
            self.history.append((stamp-self.start_time,self.position,signed32(data[27]),self.speed))
        else:self.previous=None
        a.encoder_dial.delete("all")
        a.encoder_dial.create_oval(7,7,71,71,outline="#718198",width=2)
        if sample is not None:
            angle=(self.position%65536)*2*math.pi/65536
            a.encoder_dial.create_line(39,39,39+25*math.sin(angle),39-25*math.cos(angle),fill="#66bdf7",width=3)
        a.unit_text.set("Native encoder position. Speed estimated from host sample timing; unavailable values are blank.")
        self.units();self.controls();self.graph()
    def unknown(self,exc):
        a=self.app;self.last_error=str(exc);self.live=None;self.previous=None;self.position=self.speed=None
        self.failures+=1;self.next_poll=time.monotonic()+min(2,.5*self.failures)
        a.connection_text.set("R02 LINK UNKNOWN");a.setup_state.set("Controller state unknown")
        a.setup_detail.set("Use independent stop if necessary. "+str(exc))
        a.telemetry_text.set("No valid current snapshot.")
        a.workspace_status.set("LINK UNKNOWN")
        a.message.set("Native read failed: "+str(exc)+". No write automatically retried.")
        a.encoder_dial.delete("all");self.units();self.controls();self.graph()
    def disable(self):
        if self.client is None or self.close_pending:
            self.app.message.set("No active R02 serial session. Use independent hardware stop.");return
        self.disable_pending=True
        self.app.message.set("Disable queued after current serial transaction. Use independent stop for immediate cutoff.")
    def reconnect(self):
        if self.future is not None and self.kind=="open":return
        if self.live is not None:
            self.app.message.set("Already connected to native R02.");return
        self.reopen=True;self.close_pending=True
    def disconnect(self,exit_app=False):
        if self.client is not None and (self.live is None or self.live["data"][24]):
            if not messagebox.askyesno("Disconnect R02","Disconnecting does not stop the motor. Continue?",parent=self.app.root):return
        self.exit_app=exit_app;self.close_pending=True;self.reopen=False
    def pump(self):
        if self.future is not None:
            if not self.future.done():return
            f=self.future;kind=self.kind;self.future=None
            try:
                result=f.result()
                if kind=="close":
                    if self.reopen:
                        self.close_pending=False;self.reopen=False;self.start();return
                    self.finish();return
                self.render(result)
                if kind=="open":self.app.message.set("Connected to pinned native R02. No writes sent.")
                if kind=="disable":self.app.message.set("Output inhibit confirmed by native readback.")
            except Exception as exc:
                self.unknown(exc)
                if kind=="close":
                    self.finish();return
                if kind=="open":self.app.message.set("Connection failed: "+str(exc)+". Click Connect controller to retry.")
        if self.close_pending:
            def close():
                c=self.client;self.client=None
                if c is not None:c.port.close()
            self.schedule("close",close);return
        if self.client is None:return
        if self.disable_pending:
            self.disable_pending=False
            def stop():
                self.client.stop_disable()
                result=read_snapshot(self.client)
                if not result["inhibit"] or result["data"][24]:
                    raise IOError("Output disable not confirmed")
                return result
            self.schedule("disable",stop);return
        if time.monotonic()>=self.next_poll and self.failures<3:
            self.schedule("poll",lambda:read_snapshot(self.client))
    def finish(self):
        a=self.app;a.native=None
        a.native_report_button.pack_forget();a.native_save_button.pack_forget()
        a.on_disconnected(None);a.message.set("Disconnected from R02; motor state not inferred.")
        if self.exit_app:a.close()
    def graph(self):
        a=self.app;cv=a.graph;cv.delete("all")
        view=a.graph_view.get();col={"Position":1,"Error":2,"Speed":3}.get(view)
        history=self.frozen if a.graph_paused.get() else list(self.history)
        seconds=int(a.graph_range.get().split()[0])
        rows=[] if col is None or not history else [r for r in history if r[col] is not None and r[0]>=history[-1][0]-seconds]
        a.graph_caption.set("Native R02 "+view+(" · stale" if self.live is None else "")+(" · frozen" if a.graph_paused.get() else ""))
        if len(rows)<2:
            cv.create_text(12,12,text="Load percentage not available from native R02" if col is None else "Waiting for native telemetry",fill="#b4c0ce",anchor="nw");return
        left,top=84,18;w=max(cv.winfo_width()-left-18,1);h=max(cv.winfo_height()-top-32,1)
        lo=min(r[col] for r in rows);hi=max(r[col] for r in rows)
        if lo==hi:lo-=1;hi+=1
        for i in range(5):
            y=top+h*i/4;cv.create_line(left,y,left+w,y,fill="#303844")
            cv.create_text(left-6,y,text="{:.5g}".format(hi-(hi-lo)*i/4),fill="#b4c0ce",anchor="e")
        start=rows[-1][0]-seconds
        cv.create_line(*[v for r in rows for v in (left+w*(r[0]-start)/seconds,top+h*(hi-r[col])/(hi-lo))],fill="#66bdf7",width=2)
    def freeze(self):
        if self.app.graph_paused.get():self.frozen=list(self.history)
        self.graph()
    def clear(self):
        self.history.clear();self.frozen=[];self.previous=None;self.graph()
    def report(self,save=False):
        a=self.app
        lines=["Native R02 / pinned foundation "+BASELINE,"Connection: "+a.connection_text.get(),"Last error: "+(self.last_error or "none"),"Initial full settings plus latest monitor (not a synchronized snapshot):"]
        lines.extend(FIELDS[i]+": "+show(i,v) for i,v in sorted(self.full.items()))
        if self.cached:
            lines.extend(("PC inhibit: "+str(self.cached["inhibit"]),"Storage fault: "+str(self.cached["storage"]),"Calibration fault: "+str(self.cached["calibration"])))
        report="\n".join(lines)
        if save:
            path=filedialog.asksaveasfilename(defaultextension=".txt",initialfile="R02-report.txt",filetypes=[("Text","*.txt")])
            if path:
                try:
                    with open(path,"w",encoding="utf-8") as f:f.write(report+"\n")
                except OSError as exc:a.message.set(str(exc));return
            else:return
        else:a.root.clipboard_clear();a.root.clipboard_append(report)
        a.message.set("Cached native R02 report "+("saved." if save else "copied."))
    def export(self):
        path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                with open(path,"w",newline="",encoding="utf-8") as f:
                    writer=csv.writer(f);writer.writerow(("elapsed_s","encoder_counts","native_position_error_counts","estimated_speed_counts_s"));writer.writerows(self.history)
            except OSError as exc:self.app.message.set(str(exc))


def signed32(value):
    return value-(1<<32) if value&(1<<31) else value
