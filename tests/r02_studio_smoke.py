"""Native R02 main dashboard, serial boundary modeled; no physical output."""
import pathlib,sys,tempfile,time,tkinter as tk
from unittest.mock import patch
from types import SimpleNamespace
from tkinter import ttk,messagebox
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from studio.app import Studio
from test_studio_r02_dashboard import Fake

class Port:
    closed=False
    def close(self):self.closed=True

class Client(Fake):
    def __init__(self):
        super().__init__();self.port=Port();self.inhibited=0;self.writes=[];self.read_errors=3
    def query(self,i):
        if self.read_errors and i==24:
            self.read_errors-=1
            raise IOError("simulated initial read failure")
        return super().query(i)
    def exchange(self,op,args,n):
        if op==0x8d and args==[0xfc]:return self.inhibited
        return super().exchange(op,args,n)
    def stop_disable(self):
        self.writes.append("disable");self.inhibited=1;self.drive=0

def main():
    root=tk.Tk();errors=[]
    root.report_callback_exception=lambda *args:errors.append(args)
    c=Client()
    with tempfile.TemporaryDirectory() as folder:
        location=pathlib.Path(folder)/"prefs.json"
        location.write_text('{"port":"COM12","baud":"115200","address":"E0"}',encoding="utf-8")
        silent=Client();silent.read_errors=100
        opened=[]
        def opener(device):
            opened.append(device)
            if device=="COM99":raise IOError("could not open port COM99")
            return silent if device=="COM98" else c
        with patch("serial.tools.list_ports.comports",return_value=[SimpleNamespace(device="COM12")]):
            a=Studio(root,preferences_path=location,native_opener=opener)
            root.report_callback_exception=lambda *args:errors.append(args)
            assert a.port.get()==""
            assert [w.cget("text") for w in a.sidebar.winfo_children() if isinstance(w,ttk.Button) and w.winfo_manager()]==["Dashboard","Motor setup","PID tuning","Live graphs","Calibration","Phase feedback","Diagnostics"]
            assert a.menu_bar.entrycget(0,"label")=="Advanced tools"
            assert a.advanced_tools.entrycget(0,"state")=="normal"
            assert a.advanced_tools.entrycget(1,"state")=="normal"
            with patch("studio.app.open_workflow") as workflow, patch.object(a,"create_recovery_image") as recovery:
                a.advanced_tools.invoke(0);workflow.assert_called_once_with(a)
                a.advanced_tools.invoke(1);recovery.assert_called_once_with()
            a.refresh_ports()
            assert a.port.get()=="" and tuple(a.port_picker["values"])==("COM12",)
        assert root.title()=="OpenSERVO42C Studio"
        def wait(pred):
            deadline=time.monotonic()+6
            while not pred():
                root.update();time.sleep(.01)
                if errors:raise AssertionError(errors)
                if time.monotonic()>deadline:raise AssertionError(a.message.get())
        def widgets(w):
            for child in w.winfo_children():
                yield child
                yield from widgets(child)
        messagebox.askyesno=lambda *x,**kw:(_ for _ in ()).throw(AssertionError("unexpected confirmation"))
        b=next(w for w in widgets(root) if isinstance(w,ttk.Button) and w.cget("text")=="Connect controller")
        # No implicit connection, even when a single port is available.
        b.invoke()
        assert a.native is None and not opened and "Select a serial port" in a.message.get()
        a.port.set("COM99");b.invoke()
        assert a.advanced_tools.entrycget(0,"state")=="disabled" and a.advanced_tools.entrycget(1,"state")=="disabled"
        wait(lambda:a.native is None)
        assert a.port.get()=="" and "Cannot open serial port" in a.message.get()
        assert a.advanced_tools.entrycget(0,"state")=="normal" and a.advanced_tools.entrycget(1,"state")=="normal"
        a.copy_connection_error()
        assert "COM99" in root.clipboard_get() and "could not open port" in root.clipboard_get()
        assert str(a.port_picker.cget("state"))=="normal" and str(b.cget("state"))=="normal"
        assert b.cget("text")=="Connect controller" and str(a.disconnect_button.cget("state"))=="disabled"
        # A port that opens but never replies also returns to the selector
        # after bounded read-only retries, without sending a motor command.
        a.port.set("COM98");b.invoke()
        wait(lambda:a.native is None)
        assert silent.port.closed and not silent.writes and a.port.get()==""
        assert str(a.port_picker.cget("state"))=="normal"
        a.port.set("COM12");b.invoke()
        wait(lambda:a.native is not None and "LINK UNKNOWN" in a.connection_text.get())
        assert a.native.client is c and not c.port.closed and not c.writes
        assert "simulated initial read failure" in a.native.last_error
        wait(lambda:a.native is not None and a.native.live is not None)
        assert a.factory_window is None and a.connection_text.get()=="CONNECTED"
        assert a.connect_button.cget("text")=="Connected" and str(a.connect_button.cget("state"))=="disabled"
        assert a.dashboard_motion.winfo_ismapped()
        # A populated graph must render on the actual Python/Tk version.
        root.update()
        a.native.graph()
        assert a.graph.trace_view is not None
        # Reproduce the reported renderer exception: communication remains
        # valid and a later successful redraw restores the trace.
        with patch("studio.native_graph.draw",side_effect=TypeError("simulated graph font API failure")):
            a.native.graph()
        assert a.native.live is not None and a.connection_text.get()=="CONNECTED"
        assert "simulated graph font API failure" in a.last_connection_error
        assert not c.writes
        a.native.graph()
        assert a.graph.trace_view is not None
        # Both graph surfaces use the same range and don't expose travel
        # conversion unless a linear display unit is selected.
        a.native.pages.navigate("Response trace");root.update()
        assert len(a.native.pages.graph_cards)==len(a.graph_picker["values"])
        assert sum(bool(card.winfo_manager()) for card,_,_,_ in a.native.pages.graph_cards.values())==5
        a.native.pages.popout_graph("Position");root.update();a.native.graph()
        win,cv,_,_=a.native.pages.graph_popouts["Position"]
        assert cv.trace_view is not None
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        assert "Position" not in a.native.pages.graph_popouts
        a.native.pages.graph_scroll.yview_moveto(0);root.update()
        before=a.native.pages.graph_scroll.yview()
        a.scroll_workspace(SimpleNamespace(widget=a.native.pages.trace_canvas,delta=-120,num=0))
        root.update()
        assert a.native.pages.graph_scroll.yview()[0]>before[0]
        a.graph_scale.set("Minimum span");a.graph_span.set(".01");a.native.graph();root.update()
        assert a.native.pages.span_controls.winfo_ismapped()
        assert not a.native.pages.graph_linear.winfo_manager()
        lo,hi=a.native.pages.trace_canvas.trace_view[-2:]
        assert hi-lo>=.01-1e-12
        a.graph_scale.set("Manual range");a.graph_lower.set("0");a.graph_upper.set("2")
        a.native.graph();root.update()
        assert a.native.pages.range_controls.winfo_ismapped()
        assert a.native.pages.trace_canvas.trace_view[-2:]==(0,2)
        a.travel_per_rev.set("8");a.display_unit.set("Millimeters");a.update_units();root.update()
        assert a.graph_scale.get()=="Auto" and a.native.pages.graph_linear.winfo_ismapped()
        a.display_unit.set("Revolutions");a.update_units();root.update()
        assert not a.native.pages.graph_linear.winfo_manager()
        a.native.pages.navigate("Dashboard");root.update()
        # Actual FOC mode: no UART jog panel or direction controls.
        assert not a.native.motion_selector.winfo_manager()
        assert not a.dashboard_forward.winfo_manager() and not a.dashboard_reverse.winfo_manager()
        assert not a.increment_row.winfo_manager()
        assert a.dashboard_stop.winfo_ismapped()
        # A local selection alone cannot expose or dispatch UART motion.
        a.mode_choice.set("UART");a.native.controls();root.update()
        assert not a.native.motion_selector.winfo_manager()
        assert not a.dashboard_forward.winfo_manager()
        a.native.move_steps(1)
        a.mode_choice.set("FOC");a.native.controls()
        assert not c.writes
        assert a.metric_vars[0].get()=="1.000 rev" or a.metric_vars[0].get()=="1.000 rev"
        assert a.metric_vars[1].get()=="—" and a.metric_vars[4].get()=="0 raw"
        assert str(a.baud_picker.cget("state"))=="disabled" and str(a.address_picker.cget("state"))=="disabled"
        assert "Load" not in a.graph_picker.cget("values")
        assert not a.workspace_buttons["Travel limits"].winfo_manager()
        a.native.pages.navigate("Motor setup");root.update()
        assert a.native.pages.frames["Motor setup"].winfo_ismapped()
        # A read-only diagnostic remains usable without a full synchronized
        # snapshot. Test the actual worker path without enabling the output.
        a.native.live=None
        assert a.native.diagnostic_read("8D 07")
        wait(lambda:a.native.future is None and a.native.live is not None)
        assert not c.writes
        # Simulate a native mode change with an old local position reference.
        a.native.origin=65536;a.native.target=66000;c.mode=2
        wait(lambda:a.native.live and a.native.live["data"][0]==2 and not a.native.first)
        assert a.native.origin is None and a.native.target is None
        assert a.mode_choice.get()=="UART" and not c.writes
        a.native.pages.navigate("Dashboard");root.update()
        assert a.native.motion_selector.winfo_manager()
        assert a.dashboard_forward.winfo_ismapped() and a.dashboard_reverse.winfo_ismapped()
        assert a.dashboard_stop.winfo_ismapped()
        assert not a.submit(lambda _:c.writes.append("wrong protocol"))
        a.disable()
        wait(lambda:c.inhibited and "confirmed" in a.message.get())
        assert c.writes==["disable"]
        a.disconnect()
        wait(lambda:a.native is None)
        assert c.port.closed
        assert a.advanced_tools.entrycget(0,"state")=="normal" and a.advanced_tools.entrycget(1,"state")=="normal"
        assert a.connect_button.cget("text")=="Connect controller" and str(a.connect_button.cget("state"))=="normal"
        assert str(a.port_picker.cget("state"))=="normal"
        assert str(a.workspace_buttons["Motor setup"].cget("state"))=="normal"
        assert str(a.baud_picker.cget("state"))=="readonly" and str(a.address_picker.cget("state"))=="readonly"
        assert not a.workspace_buttons["Travel limits"].winfo_manager()
        a.worker.shutdown(wait=True)
    root.destroy()
    print("PASS: pinned R02 connection in full dashboard; no motion or write on connect; verified Disable, clean close and independent UI retained.")
def test_window_close():
    # Invoke the actual registered window-manager close command, not a
    # synthetic destroy. Check both the Tk window and serial worker exit.
    for scenario in ("disconnected","opening","failed-open","closing","connected","callback-failure"):
        root=tk.Tk();errors=[];destroyed=[]
        root.report_callback_exception=lambda *args:errors.append(args)
        root.bind("<Destroy>",lambda event:destroyed.append(True) if event.widget is root else None)
        c=Client();c.read_errors=0 if scenario in ("connected","callback-failure") else 100
        def opener(device):
            time.sleep(.05)
            if scenario=="failed-open":raise IOError("could not open port")
            return c
        with tempfile.TemporaryDirectory() as folder:
            a=Studio(root,preferences_path=pathlib.Path(folder)/"prefs.json",native_opener=opener)
            root.report_callback_exception=lambda *args:errors.append(args)
            def wait(predicate):
                deadline=time.monotonic()+6
                while not predicate():
                    root.update();time.sleep(.01)
                    if errors:raise AssertionError(errors)
                    if time.monotonic()>deadline:raise AssertionError(scenario+" did not finish")
            messagebox.askyesno=lambda *args,**kwargs:(_ for _ in ()).throw(AssertionError("unexpected confirmation"))
            if scenario!="disconnected":
                a.port.set("COM12");a.connect_native()
                if scenario in ("connected","callback-failure"):
                    wait(lambda:a.native and a.native.live is not None and a.native.future is None)
                    if scenario=="callback-failure":
                        native=a.native;original=native.pump
                        def fail_once():
                            native.pump=original
                            raise RuntimeError("simulated UI callback failure")
                        native.pump=fail_once
                        wait(lambda:"simulated UI callback failure" in a.last_connection_error)
                        assert a.ui_error_path.exists()
                elif scenario=="closing":
                    a.disconnect()
                    assert a.native.close_pending
            root.tk.call(root.protocol("WM_DELETE_WINDOW"))
            wait(lambda:bool(destroyed))
            assert not errors and not c.writes
            assert a.native is None
            if scenario in ("opening","closing","connected","callback-failure"):assert c.port.closed
            assert a.worker._shutdown
            a.worker.shutdown(wait=True)
    print("PASS: actual window close exits Studio and its serial worker from disconnected, connecting, failed, closing and connected states.")
if __name__=="__main__":
    main()
    test_window_close()

