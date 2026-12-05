"""Capture the real Studio UI with synthetic, read-only demonstration telemetry.

Run from the repository root with Python, Tk, Pillow and a display:
  python development/capture_dashboard.py docs/assets/studio-dashboard.png
"""
import pathlib
import sys
import tempfile
import time
import tkinter as tk
from PIL import ImageGrab

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from studio.app import Studio
from studio.controller_dashboard import MONITOR_GROUPS
from studio.controller_native import SIGNATURE, MONITOR_SIGNATURE
from studio.controller_windows import ControllerWindows

class DemoPort:
    baudrate=115200
    def close(self):pass

class DemoController:
    abi=0x00010004
    address=0xe0
    interface='Simulated controller'
    port=DemoPort()
    def identify(self):return 2
    def calibration_fault(self):return False
    def query(self,i):
        return {0:2,1:115200,2:0xe0,3:16,4:1200,6:2,7:1,8:1,11:25,12:286,13:1200,14:3276,19:65535,21:1638,22:1,23:1638,24:1,27:8,28:1600,29:1600,31:1,32:84,33:8192,35:1,36:1,37:1,38:32768,42:2055,43:2046,44:64}.get(i,0)
    def scalar(self,i):
        if i<45:return self.query(i)
        return {0xed:SIGNATURE,0xcf:MONITOR_SIGNATURE,0xf1:4,0xf5:400,0xf6:3,0xfb:1,0xfc:0,0xe4:0x5a455233,0xe5:0,0xe3:0x12001,0xec:0x41535931,0xe7:0x55415231,0xe6:0x43414c31,0xfa:0x54554e45}.get(i,0)
    def exchange(self,op,args,n):
        if op!=0x8d:raise AssertionError('Screenshot must never send a motor command')
        i=args[0]
        if 0xd0<=i<=0xd7:
            bits=8 if i<0xd5 else 16
            values=[self.scalar(x) for x in MONITOR_GROUPS[i-0xd0]]
            return sum(x<<(bits*j) for j,x in enumerate(values)) if max(values)<1<<bits else 0xffffffff
        return self.scalar(i)
    def encoder_sample(self,mode):return (time.monotonic(),32768) if mode else None

def main():
    output=pathlib.Path(sys.argv[1]).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    root=tk.Tk();errors=[]
    with tempfile.TemporaryDirectory() as folder:
        windows=ControllerWindows(root,Studio,pathlib.Path(folder)/'prefs.json',native_opener=lambda _:DemoController())
        windows.default_exception_handler=lambda *args:errors.append(args)
        app=windows.open();window=app.root
        window.geometry('1300x1200+0+0')
        app.port.set('DEMO');app.connect_native()
        deadline=time.monotonic()+8
        while not (app.native and app.native.live and app.native.future is None):
            root.update();time.sleep(.005)
            if errors:raise RuntimeError(errors)
            if time.monotonic()>deadline:raise RuntimeError(app.message.get())
        session=app.native;session.next_poll=float('inf')
        # Example trace only, not measured controller output.
        session.history.clear()
        for i in range(61):
            t=i/6
            u=max(0.,min(1.,(t-1.5)/5))
            position=32768*(3*u*u-2*u*u*u)
            speed=32768*6*u*(1-u)/5 if 0<u<1 else 0
            session.history.append((t,position,8,speed,84,2055,2046,64,32768))
        session.target=32768;session.speed=0
        app.display_unit.set('Degrees');app.graph_view.set('Position');app.graph_range.set('10 s');session.units()
        app.connection_text.set('DEMO · SIMULATED')
        app.telemetry_text.set('Encoder status 0 | LUT 1 / 1 / 1 | ADC raw 2055 / 2046 | Simulated telemetry')
        app.message.set('Dashboard preview — simulated controller and example trace. No physical hardware connected.')
        window.title('OpenSERVO42C Studio — demonstration')
        root.update_idletasks();session.graph();root.update_idletasks()
        if errors:raise RuntimeError(errors)
        if not app.graph.winfo_ismapped() or app.graph.trace_view is None:raise RuntimeError('Dashboard graph is not visible')
        ImageGrab.grab(bbox=(window.winfo_rootx(),window.winfo_rooty(),window.winfo_rootx()+window.winfo_width(),window.winfo_rooty()+window.winfo_height())).save(output)
        app.worker.shutdown(wait=True);root.destroy()

if __name__=='__main__':main()
