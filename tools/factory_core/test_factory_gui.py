"""Headless factory Studio integration smoke test; never opens physical serial."""
import time
import tkinter as tk
from tkinter import ttk,messagebox
from factory_studio import gui
from test_factory_studio import Fake

class Port:
    closed=False
    def close(self):self.closed=True

class Bench(Fake):
    def __init__(self):
        super().__init__();self.port=Port();self.inhibited=False;self.owned=False
        for i,v in {7:1,11:25,19:65535,24:1,31:1,35:1,36:1,37:1,4:1200}.items():self.data[i]=v
    def exchange(self,op,args,n):
        if op==0x8d and args==[0xfe]:return 0x4f533432
        if op==0x8d and args==[0xfd]:return 0x00010003
        if op==0x8d and args==[0xfc]:return int(self.inhibited)
        if op==0x8d and args==[0xfb]:return int(self.owned)
        if op==0x8e:
            self.writes.append((op,args))
            v=args[0]
            if v==0:
                self.owned=self.inhibited=True
                for i in (24,25,31):self.data[i]=0
            elif v in (1,2,3) and self.inhibited:self.data[0]=v-1
            elif v==4 and self.inhibited:self.inhibited=False;self.data[24]=self.data[31]=1
            else:return 0
            return 1
        if op==0x30:return 65536
        if op==0xfd:
            self.writes.append((op,args));self.data[25]=2;return 1
        return super().exchange(op,args,n)

def main():
    root=tk.Tk();root.geometry("920x660");errors=[]
    root.report_callback_exception=lambda *x:errors.append(x)
    messagebox.askyesno=lambda *a,**k:True
    c=Bench();panel=gui(c,parent=root)
    def widgets(w):
        yield w
        for child in w.winfo_children():yield from widgets(child)
    def button(label):return next(w for w in widgets(panel) if isinstance(w,ttk.Button) and w.cget("text")==label)
    def labels():return [str(w.cget("text")) for w in widgets(panel) if isinstance(w,ttk.Label)]
    def wait(pred):
        end=time.monotonic()+5
        while time.monotonic()<end:
            root.update();time.sleep(.01)
            if errors:raise AssertionError(errors)
            if pred():return
        raise AssertionError("timeout "+str(labels()))
    wait(lambda:any("live read complete" in s for s in labels()))
    wait(lambda:any("estimated speed" in s for s in labels()))
    assert not c.writes,c.writes
    assert not c.writes,c.writes
    assert any(isinstance(w,ttk.Entry) and w.get()=="1200" for w in widgets(panel))
    button("Disable output").invoke()
    wait(lambda:c.inhibited and any("Output disabled by controller readback" in s for s in labels()))
    button("Enable").invoke()
    wait(lambda:not c.inhibited and any("Drive enabled (controller readback)" in s for s in labels()))
    wait(lambda:str(button("Forward").cget("state"))=="normal")
    button("Forward").invoke()
    wait(lambda:any("Move accepted:" in s for s in labels()))
    assert c.writes[-1]==(0xfd,[0x81,0,0,0,89]),c.writes
    button("Disable output").invoke()
    wait(lambda:c.inhibited and any("Output disabled by controller readback" in s for s in labels()))
    wait(lambda:panel.factory_close())
    root.destroy();assert c.port.closed
    print("PASS: embedded factory GUI, automatic readback, explicit disable/enable, finite move and close.")

if __name__=="__main__":main()
