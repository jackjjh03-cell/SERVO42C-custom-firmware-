"""Native R02 main dashboard, serial boundary modeled; no physical output."""
import pathlib,sys,tempfile,time,tkinter as tk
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
        a=Studio(root,preferences_path=pathlib.Path(folder)/"prefs.json",native_opener=lambda device:c)
        a.port.set("COM12")
        assert "Rework 2026.12.02-b" in root.title()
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
        b.invoke()
        wait(lambda:a.native is not None and "LINK UNKNOWN" in a.connection_text.get())
        assert a.native.client is c and not c.port.closed and not c.writes
        assert "simulated initial read failure" in a.native.last_error
        wait(lambda:a.native is not None and a.native.live is not None)
        assert a.factory_window is None and "R02 ABI 4" in a.connection_text.get()
        assert a.dashboard_motion.winfo_ismapped()
        assert not c.writes
        assert a.metric_vars[0].get()=="1.000 rev" or a.metric_vars[0].get()=="1.000 rev"
        assert a.metric_vars[1].get()=="—" and a.metric_vars[4].get()=="—"
        assert not a.workspace_buttons["Travel limits"].winfo_manager()
        a.native.pages.navigate("Motor setup");root.update()
        assert a.native.pages.frames["Motor setup"].winfo_ismapped()
        a.native.pages.navigate("Dashboard");root.update()
        assert not a.submit(lambda _:c.writes.append("wrong protocol"))
        a.disable()
        wait(lambda:c.inhibited and "confirmed" in a.message.get())
        assert c.writes==["disable"]
        a.disconnect()
        wait(lambda:a.native is None)
        assert c.port.closed
        assert str(a.workspace_buttons["Motor setup"].cget("state"))=="normal"
        a.worker.shutdown(wait=True)
    root.destroy()
    print("PASS: pinned R02 connection in full dashboard; no motion or write on connect; verified Disable, clean close and independent UI retained.")
if __name__=="__main__":main()
