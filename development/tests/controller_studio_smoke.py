"""Native controller main dashboard, serial boundary modeled; no physical output."""
import pathlib,sys,tempfile,time,tkinter as tk
from unittest.mock import patch
from types import SimpleNamespace
from tkinter import ttk,messagebox
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]))
from studio.app import Studio
from test_studio_controller_dashboard import Fake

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
            client=silent if device=="COM98" else c
            client.port=Port()
            return client
        with patch("serial.tools.list_ports.comports",return_value=[SimpleNamespace(device="COM12")]):
            a=Studio(root,preferences_path=location,native_opener=opener)
            root.report_callback_exception=lambda *args:errors.append(args)
            assert a.port.get()==""
            assert [w.cget("text") for w in a.sidebar.winfo_children() if isinstance(w,ttk.Button) and w.winfo_manager()]==["Dashboard","Motor setup","PID tuning","Live graphs","Calibration","Diagnostics"]
            assert not a.root.cget("menu")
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
        wait(lambda:a.native is None)
        assert a.port.get()=="COM99" and "Cannot open serial port" in a.message.get()
        a.copy_connection_error()
        assert "COM99" in root.clipboard_get() and "could not open port" in root.clipboard_get()
        assert str(a.port_picker.cget("state"))=="normal" and str(b.cget("state"))=="normal"
        assert b.cget("text")=="Connect controller" and str(a.disconnect_button.cget("state"))=="disabled"
        # A port that opens but never replies also returns to the selector
        # after bounded read-only retries, without sending a motor command.
        a.port.set("COM98");b.invoke()
        wait(lambda:a.native is None)
        assert silent.port.closed and not silent.writes and a.port.get()=="COM98"
        assert str(a.port_picker.cget("state"))=="normal"
        a.port.set("COM12");b.invoke()
        wait(lambda:a.native is not None and a.native.live is not None)
        assert a.native.client is c and not c.port.closed and not c.writes
        assert "simulated initial read failure" in a.last_connection_error
        assert opened.count("COM12")==2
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
        # Individual graph settings must not change any other graph or
        # the Dashboard's motion units. Popouts use the same per-view state.
        pages=a.native.pages
        pages.navigate("Response trace");pages.graph_tabs.select(0);root.update()
        assert len(pages.graph_cards)==len(a.graph_picker["values"])
        assert not a.workspace_buttons["Phase feedback"].winfo_manager()
        assert set(k for k,v in pages.graph_axis_widgets.items() if "unit" in v)=={"Position","Error"}
        opt=pages.graph_options["Position"];widgets=pages.graph_axis_widgets["Position"]
        pages.popout_graph("Position");root.update();a.native.graph()
        win,cv,_,_=pages.graph_popouts["Position"]
        assert cv.trace_view is not None
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        assert "Position" not in pages.graph_popouts
        opt["scale"].set("Minimum span");opt["span"].set(".01")
        widgets["scale"].event_generate("<<ComboboxSelected>>");root.update()
        assert widgets["span"].winfo_ismapped()
        lo,hi=pages.graph_cards["Position"][1].trace_view[-2:]
        assert hi-lo>=.01-1e-12
        opt["scale"].set("Manual range");opt["lower"].set("0");opt["upper"].set("2")
        widgets["scale"].event_generate("<<ComboboxSelected>>");root.update()
        assert pages.graph_cards["Position"][1].trace_view[-2:]==(0,2)
        assert pages.graph_options["Speed"]["scale"].get()=="Auto"
        a.travel_per_rev.set("8");opt["unit"].set("Millimeters")
        widgets["unit"].event_generate("<<ComboboxSelected>>");root.update()
        assert opt["scale"].get()=="Auto" and widgets["lead"].winfo_ismapped()
        assert a.display_unit.get()!="Millimeters"
        opt["unit"].set("Revolutions");widgets["unit"].event_generate("<<ComboboxSelected>>");root.update()
        assert not widgets["lead"].winfo_manager()
        # Scrollable System page remains reachable at the minimum window size.
        root.geometry("850x560");pages.navigate("Motor setup");pages.setup_tabs.select(0);root.update()
        pages.system_scroll.yview_moveto(1);root.update()
        assert pages.system_scroll.yview()[0]>0 and pages.system_scroll.yview()[1]>.99, (
            pages.system_scroll.yview(),pages.system_scroll.cget("scrollregion"),
            pages.system_scroll.winfo_geometry(),pages.system_scroll.winfo_ismapped(),
            pages.system_inner.winfo_geometry(),pages.system_inner.winfo_reqheight(),
            pages.setup_tabs.winfo_geometry(),pages.setup_tabs.select(),
            a.workspace_book.select(),root.winfo_geometry())
        pages.system_scroll.yview_moveto(0)
        # F1 and pointer hover both use real visible overlays and no Toplevel.
        widget=pages.system_rows["Microsteps (1–256)"][1]
        widget.event_generate("<Enter>");root.update()
        deadline=time.monotonic()+2
        def tooltip_visible():
            return any(isinstance(w,tk.Label) and w.winfo_ismapped() and "pulse-to-position scale" in str(w.cget("text")) for w in root.winfo_children())
        wait(tooltip_visible)
        widget.event_generate("<Leave>");root.update();assert not tooltip_visible()
        root.geometry("1100x780")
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
        assert a.metric_vars[1].get()=="—" and a.metric_vars[4].get()=="—"
        assert a.demand_reference.get()=="Output disabled"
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
        assert a.connect_button.cget("text")=="Connect controller" and str(a.connect_button.cget("state"))=="normal"
        assert str(a.port_picker.cget("state"))=="normal"
        assert str(a.workspace_buttons["Motor setup"].cget("state"))=="normal"
        assert str(a.baud_picker.cget("state"))=="readonly" and str(a.address_picker.cget("state"))=="readonly"
        assert not a.workspace_buttons["Travel limits"].winfo_manager()
        a.worker.shutdown(wait=True)
    root.destroy()
    print("PASS: native controller connection in full dashboard; no motion or write on connect; verified Disable, clean close and independent UI retained.")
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

