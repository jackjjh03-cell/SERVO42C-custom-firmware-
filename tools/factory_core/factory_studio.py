#!/usr/bin/env python3
"""Factory-core R02 desktop commissioning companion. No automatic motion."""
import argparse
import time

FIELDS=("Control mode","UART baud","UART address","Microsteps","Current raw","Direction",
"Enable mode","Protection","Interpolation","Auto display sleep","Alternate microsteps","Motor geometry",
"Current-loop gain raw (factory Q11 / ACC)","PWM limit raw","Position error limit","Origin mode","Origin speed",
"Origin direction","Origin position","Saved motion","Acceleration index","Kp raw","Ki raw","Kd raw",
"Drive enabled","UART motion state","Stall","Position error","Pulse position","Target","UART speed",
"UART enable request","Control output","Encoder angle","Encoder status","LUT ready","Knot valid",
"LUT valid","Feedback position","Startup state","Stall fault","Protection","ADC feedback 1",
"ADC feedback 2","Phase index")

# R02 uses original menu indices, NOT custom-firmware raw counts.
# Only writes that do not change control mode, geometry or serial connection are offered.
# No enable, move, calibration, factory reset or saved-motion commands.
SETTINGS={
    "Current index (0–12)":(0x83,0,12,4,lambda x:x*200),
    "Microsteps (1–256)":(0x84,1,256,3,lambda x:x),
    "EN (0=L, 1=H, 2=Hold)":(0x85,0,2,6,lambda x:x),
    "Direction (0=CW, 1=CCW)":(0x86,0,1,5,lambda x:x),
    "Protection (1=on)":(0x88,1,1,7,lambda x:x),
    "Interpolation (0=off, 1=on)":(0x89,0,1,8,lambda x:x),
}
TUNING={"Kp raw":(0xa1,21),"Ki raw":(0xa2,22),"Kd raw":(0xa3,23),
        "Current-loop gain raw (factory Q11 / ACC)":(0xa4,12),"PWM limit raw":(0xa5,13)}

def packet(address,op,*args):
    b=bytes((address,op,*args))
    return b+bytes((sum(b)&255,))

def parse_reply(data,address,n):
    if len(data)!=n+2 or data[0]!=address or (sum(data[:-1])&255)!=data[-1]:
        raise IOError("Invalid or incomplete factory reply. Check R02, baud and address; no write retry.")
    return int.from_bytes(data[1:-1],"big")

class FactoryClient:
    def __init__(self,port,address=0xe0,echo=False):
        self.port=port;self.address=address;self.echo=echo
    def exchange(self,op,args,n):
        f=packet(self.address,op,*args)
        self.port.reset_input_buffer()
        if self.port.write(f)!=len(f):raise IOError("Partial factory write; outcome unknown. No automatic retry.")
        self.port.flush()
        if self.echo and self.port.read(len(f))!=f:raise IOError("Serial echo mismatch")
        return parse_reply(self.port.read(n+2),self.address,n)
    def query(self,index):
        if not 0<=index<len(FIELDS):raise ValueError("Unknown field")
        return self.exchange(0x8d,[index],4)
    def identify(self):
        # Versioned factory-core interface; old R02 is supported explicitly.
        signature=self.exchange(0x8d,[0xfe],4)
        if signature==0x4f533432:
            self.abi=self.exchange(0x8d,[0xfd],4)
            if self.abi not in (0x00010001,0x00010002):
                raise IOError("Unsupported factory-core Studio ABI")
            self.interface="factory-core ABI "+str(self.abi&0xffff)
        elif signature==0xffffffff and self.exchange(0x8d,[0xff],4)==0xffffffff:
            self.abi=0
            self.interface="legacy R02 (unversioned)"
        else:raise IOError("Factory-core diagnostic signature not recognized")
        mode=self.query(0);address=self.query(2)
        if mode not in (0,1,2) or address!=self.address:
            raise IOError("Factory-core mode/address readback invalid")
        return mode
    def report(self):
        self.identify()
        data=[self.query(i) for i in range(len(FIELDS))]
        if data[0] not in (0,1,2) or data[2]!=self.address or data[6] not in (0,1,2):
            raise IOError("Not a verified R02 diagnostic response")
        return data
    def pc_inhibited(self):
        self.identify()
        if self.abi!=0x00010002:raise ValueError("Factory-core ABI 2 required")
        value=self.exchange(0x8d,[0xfc],4)
        if value not in (0,1):raise IOError("Invalid inhibit readback")
        return bool(value)
    def inhibit(self):
        self.identify()
        if self.abi!=0x00010002:raise ValueError("Factory-core ABI 2 required")
        if self.exchange(0x8e,[0],1)!=1:raise IOError("Output inhibit rejected")
        if not self.pc_inhibited() or self.query(24)!=0 or self.exchange(0x3a,[],1)!=2:
            raise IOError("Output inhibit not confirmed; use independent stop")
    def select_mode(self,mode):
        if mode not in (0,1,2):raise ValueError("Invalid factory mode")
        if not self.pc_inhibited() or self.query(24) or self.query(25) or self.query(19)!=65535:
            raise ValueError("Inhibit output, stop motion and clear saved motion first")
        if self.query(0)==mode:return
        if self.exchange(0x8e,[mode+1],1)!=1:raise IOError("Mode selection rejected; no retry")
        if self.identify()!=mode or not self.pc_inhibited() or self.query(24) or self.query(31):
            raise IOError("Mode or disabled state not confirmed; do not enable")
    def release_inhibit(self):
        if not self.pc_inhibited():raise ValueError("Assert PC inhibit before explicit enable")
        if self.exchange(0x8e,[4],1)!=1:raise ValueError("Enable rejected by factory-core interlock")
        if self.pc_inhibited():raise IOError("Inhibit release not confirmed")
        # External EN can remain inactive. Return actual drive state, not an ACK.
        for _ in range(10):
            if self.query(24)==1:return True
            time.sleep(.05)
        return False
    def disabled(self):
        # Factory refresh can re-enable after menu changes outside CR_UART.
        # Require the actual UART mode, not the EN label alone.
        mode=self.identify()
        guarded=self.abi==0x00010002 and self.pc_inhibited()
        if (not guarded and mode!=2) or any(self.query(i)!=0 for i in (24,25,31)) or self.exchange(0x3a,[],1)!=2:
            raise ValueError("Refused: select CR_UART, stop motion and disable the drive at the controller.")
    def stop_disable(self):
        mode=self.identify()
        if self.abi==0x00010002:
            self.inhibit();return
        if mode!=2:raise ValueError("Software stop is available in CR_UART only; use independent hardware stop in other modes.")
        # Disable first rather than waiting for a motion stop acknowledgement.
        # No enable command is available here. A serial failure cannot prove
        # output is disabled; the operator's independent stop is mandatory.
        if self.exchange(0xf3,[0],1)!=1:raise IOError("Disable command rejected; use independent hardware stop.")
        if self.exchange(0xf7,[],1)!=1:raise IOError("Stop command rejected; use independent hardware stop.")
        for _ in range(10):
            try:self.disabled();return
            except ValueError:time.sleep(.05)
        raise IOError("Drive disable not confirmed; use independent hardware stop.")
    def write_setting(self,name,value):
        op,lo,hi,field,expected=SETTINGS[name]
        if not lo<=value<=hi:raise ValueError("Value outside menu range")
        self.disabled()
        if self.query(field)==expected(value):return expected(value)
        if self.exchange(op,[value&255],1)!=1:raise IOError("Factory write rejected; no retry")
        self.disabled()
        actual=self.query(field)
        if actual!=expected(value):raise IOError("Readback differs; do not retry automatically")
        return actual
    def write_tuning(self,name,value):
        op,field=TUNING[name]
        if not 0<=value<=(1200 if op==0xa5 else 65535):raise ValueError("Raw range exceeded")
        self.disabled()
        if self.query(field)==value:return value
        if self.exchange(op,[value>>8,value&255],1)!=1:raise IOError("Factory tuning rejected")
        self.disabled()
        if self.query(field)!=value:raise IOError("Readback differs; no retry")
        return value

def show(i,v):
    if i==0:return {0:"CR_OPEN",1:"CR_vFOC",2:"CR_UART"}.get(v,str(v))
    if i==6:return {0:"L",1:"H",2:"Hold"}.get(v,str(v))
    if i==2:return "0x%02X"%v
    if i in (27,28,29,32,38,42,43) and v&0x80000000:return str(v-0x100000000)
    return str(v)

def report_text(data):
    return "Factory-core R02 diagnostic report\n"+time.strftime("%Y-%m-%d %H:%M:%S")+"\n"+"\n".join("%s: %s"%(name,show(i,data[i])) for i,name in enumerate(FIELDS))

def gui(c, parent=None, on_close=None):
    import tkinter as tk
    from tkinter import ttk,messagebox
    root=tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title("OpenSERVO42C Studio — Factory core");root.geometry("750x660")
    root.configure(bg="#202124")
    if parent is None:
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background="#202124",foreground="#e6e6e6",fieldbackground="#303238")
        style.configure("Treeview",background="#282a2e",fieldbackground="#282a2e",foreground="#e6e6e6")
        style.configure("TButton",background="#383b42");style.map("TButton",background=[("active","#50545d")])
    main=ttk.Frame(root,padding=12);main.pack(fill="both",expand=True)
    ttk.Label(main,text="Factory-core R02 | original control and storage",font=("TkDefaultFont",12,"bold")).pack(anchor="w")
    ttk.Label(main,text="Experimental factory core. Use independent power removal. Calibration uses the original controller menu. ABI 2 separates mode selection from output enable.",wraplength=700).pack(anchor="w",pady=6)
    frame=ttk.Frame(main);frame.pack(fill="both",expand=True)
    tree=ttk.Treeview(frame,columns=("name","value"),show="headings")
    tree.heading("name",text="Controller field");tree.heading("value",text="Value");tree.column("name",width=360);tree.column("value",width=200)
    for i,name in enumerate(FIELDS):tree.insert("","end",iid=str(i),values=(name,"—"))
    bar=ttk.Scrollbar(frame,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left",fill="both",expand=True);bar.pack(side="right",fill="y")
    status=tk.StringVar(value="Disconnected from diagnostics until Refresh")
    ttk.Label(main,textvariable=status,wraplength=700).pack(anchor="w",pady=5)
    cache=[]
    def refresh():
        try:
            data=c.report();cache[:]=data
            for i,name in enumerate(FIELDS):tree.item(str(i),values=(name,show(i,data[i])))
            status.set(c.interface+" — live read complete; fields sampled sequentially.")
        except Exception as e:status.set(str(e))
    def copy():
        if not cache:return
        root.clipboard_clear();root.clipboard_append(report_text(cache));status.set("Report copied.")
    buttons=ttk.Frame(main);buttons.pack(fill="x")
    ttk.Button(buttons,text="Refresh",command=refresh).pack(side="left")
    ttk.Button(buttons,text="Copy report",command=copy).pack(side="left",padx=8)
    def stop():
        try:c.stop_disable();refresh();status.set("UART stop and disable verified by readback.")
        except Exception as e:status.set(str(e));messagebox.showerror("Stop not confirmed",str(e))
    ttk.Button(buttons,text="Stop & disable",command=stop).pack(side="right")
    control=ttk.LabelFrame(main,text="Motor control — factory ABI 2",padding=8);control.pack(fill="x",pady=6)
    mode_choice=tk.StringVar(value="FOC")
    ttk.Combobox(control,textvariable=mode_choice,values=("OPEN","FOC","UART"),state="readonly",width=10).pack(side="left")
    def select():
        try:
            c.select_mode(("OPEN","FOC","UART").index(mode_choice.get()));refresh()
            status.set("Mode readback matched. Output inhibited.")
        except Exception as e:status.set(str(e))
    ttk.Button(control,text="Apply mode",command=select).pack(side="left",padx=4)
    def enable():
        if not messagebox.askyesno("Explicit output enable","Experimental firmware: confirm unloaded, secured motor, current-limited supply and independent power cutoff. The motor may energize or move. Continue?"):return
        try:
            enabled=c.release_inhibit();refresh()
            status.set("Drive enabled (controller readback)." if enabled else "PC inhibit released; drive enable not confirmed. Check physical EN.")
        except Exception as e:status.set(str(e))
    ttk.Button(control,text="Enable / release inhibit",command=enable).pack(side="left",padx=4)
    ttk.Button(control,text="Inhibit output",command=stop).pack(side="right")
    edit=ttk.LabelFrame(main,text="Persistent settings — output disabled",padding=8);edit.pack(fill="x",pady=10)
    options=tuple(SETTINGS)+tuple(TUNING)
    selected=tk.StringVar(value=options[0]);value=tk.StringVar()
    ttk.Combobox(edit,textvariable=selected,values=options,state="readonly",width=34).pack(side="left")
    ttk.Entry(edit,textvariable=value,width=10).pack(side="left",padx=8)
    def apply():
        try:
            name=selected.get();v=int(value.get(),0)
            if not messagebox.askyesno("Persistent write","Confirm motor motion is independently prevented, the drive is disabled and the selected mode is appropriate, and the value is appropriate.\n\nOne write will be attempted. No automatic retry."):return
            result=c.write_setting(name,v) if name in SETTINGS else c.write_tuning(name,v)
            refresh();status.set("Readback matched: {}. Power-cycle persistence not yet verified.".format(result))
        except Exception as e:status.set(str(e));messagebox.showerror("Write failed",str(e))
    ttk.Button(edit,text="Apply & read back",command=apply).pack(side="left")
    root.after_idle(refresh)
    if parent is not None:
        def close():
            try:c.port.close()
            finally:
                root.destroy()
                if on_close:on_close()
        root.protocol("WM_DELETE_WINDOW",close)
        root.factory_close=close
        return root
    root.mainloop()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("port");p.add_argument("--baud",type=int,default=115200)
    p.add_argument("--address",type=lambda s:int(s,0),default=0xe0)
    p.add_argument("--echo",action="store_true");p.add_argument("--dump",action="store_true")
    a=p.parse_args()
    if not 0xe0<=a.address<=0xe9:p.error("Address must be 0xE0–0xE9")
    import serial
    with serial.Serial(a.port,a.baud,timeout=1.0,write_timeout=1.0) as port:
        c=FactoryClient(port,a.address,a.echo)
        if a.dump:print(report_text(c.report()))
        else:gui(c)
if __name__=="__main__":main()
