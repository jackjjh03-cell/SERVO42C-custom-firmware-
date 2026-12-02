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
    panel.factory_disable()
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
    # Exercise the actual main Studio Connect controller path, not only the
    # factory panel. Stub physical serial and identity at their boundaries.
    import pathlib,sys,tempfile,types
    from unittest.mock import patch
    sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]))
    from studio.app import Studio
    from tools.factory_core import factory_studio as module
    class MockSerial:
        def __init__(self,**kw):self.closed=False;self.port=None
        def open(self):pass
        def close(self):self.closed=True
    root=tk.Tk()
    root.report_callback_exception=lambda *x:errors.append(x)
    with tempfile.TemporaryDirectory() as folder:
        app=Studio(root,lambda device:None,pathlib.Path(folder)/'prefs.json')
        app.port.set("COM12")
        dialogs=[]
        messagebox.askyesno=lambda *a,**k: (_ for _ in ()).throw(AssertionError("unexpected connect confirmation"))
        def connected(client,parent,on_close):
            p=ttk.Frame(parent);p.place(x=0,y=0,relwidth=1,relheight=1)
            def close():
                client.port.close();p.destroy();on_close();return True
            p.factory_close=close
            return p
        def identify(client):
            client.interface="factory-core ABI 4";client.abi=0x00010004;return 1
        with patch.dict(sys.modules,{"serial":types.SimpleNamespace(Serial=MockSerial)}), patch.object(module.FactoryClient,"identify",identify), patch.object(module,"gui",connected), patch.object(messagebox,"showerror",lambda *a,**k:dialogs.append(a)):
            app.open_factory_core()
            assert app.factory_window is not None and "FACTORY CORE" in app.connection_text.get()
            app.factory_window.factory_close()
            with patch.object(module.FactoryClient,"identify",side_effect=IOError("reply timeout")):
                app.open_factory_core()
                assert app.factory_window is None and app.connection_text.get()=="DISCONNECTED"
                assert len(dialogs)==1 and "reply timeout" in dialogs[0][1] and "FACTORY-CORE-R02-application.hex" in dialogs[0][1]
        root.destroy()
    print("PASS: primary Connect controller has no confirmation, opens the matching workspace, and visibly reports identification failures.")

if __name__=="__main__":main()
