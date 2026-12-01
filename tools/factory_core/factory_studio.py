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
    from concurrent.futures import ThreadPoolExecutor

    # Inside main Studio, use its existing root and theme, not another window.
    standalone=parent is None
    root=tk.Tk() if standalone else ttk.Frame(parent)
    if standalone:
        root.title("OpenSERVO42C Studio — Factory core")
        root.geometry("920x660")
        root.configure(bg="#20252d")
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background="#20252d",foreground="#e2e8ef",fieldbackground="#151a21")
        style.configure("Treeview",background="#151a21",fieldbackground="#151a21",foreground="#e2e8ef")
        style.configure("TButton",background="#354252")
        style.map("TButton",background=[("active","#465a71")])
    else:
        root.place(x=0,y=0,relwidth=1,relheight=1);root.lift()
    worker=ThreadPoolExecutor(max_workers=1)
    pending=None
    cache=[]
    active=True
    last_poll=0.0
    healthy=False
    stop_queued=False
    controls=[]
    main=ttk.Frame(root,padding=12);main.pack(fill="both",expand=True)
    header=ttk.Frame(main);header.pack(fill="x",pady=(0,8))
    ttk.Label(header,text="OpenSERVO42C Studio  |  Factory core",font=("TkDefaultFont",14,"bold")).pack(side="left")
    status=tk.StringVar(value="Reading controller configuration…")
    ttk.Label(main,textvariable=status,wraplength=740).pack(fill="x",pady=(0,5))
    ttk.Label(main,text="Experimental hardware build. Use independent power removal. No automatic motion or enable.",wraplength=740).pack(anchor="w")
    tabs=ttk.Notebook(main);tabs.pack(fill="both",expand=True,pady=6)
    dash=ttk.Frame(tabs,padding=12);tabs.add(dash,text="Dashboard")
    setup=ttk.Frame(tabs,padding=12);tabs.add(setup,text="Motor setup")
    diag=ttk.Frame(tabs,padding=12);tabs.add(diag,text="Diagnostics")
    metrics=ttk.Frame(dash);metrics.pack(fill="x",pady=(0,8))
    variables={}
    for i,(field,title) in enumerate(((0,"Operating mode"),(24,"Drive"),(26,"Stall"),(33,"Encoder angle"),(27,"Position error"),(4,"Current command"))):
        box=ttk.LabelFrame(metrics,text=title,padding=8);box.grid(row=i//3,column=i%3,sticky="nsew",padx=4,pady=4)
        metrics.columnconfigure(i%3,weight=1)
        var=tk.StringVar(value="—");variables[field]=var
        ttk.Label(box,textvariable=var,font=("TkDefaultFont",15,"bold")).pack(anchor="w")
    control=ttk.LabelFrame(dash,text="Motor control",padding=8);control.pack(fill="x",pady=8)
    mode_choice=tk.StringVar(value="FOC")
    modes=("OPEN","FOC","UART")
    picker=ttk.Combobox(control,textvariable=mode_choice,values=modes,state="readonly",width=10)
    picker.pack(side="left")
    mode_readback=tk.StringVar(value="PC inhibit: unknown")
    ttk.Label(dash,textvariable=mode_readback).pack(anchor="w")
    ttk.Label(dash,text="Calibration uses the original controller menu. Position/velocity commands are not available on this factory build yet.",wraplength=720).pack(anchor="w",pady=8)
    tree=ttk.Treeview(diag,columns=("name","value"),show="headings")
    tree.heading("name",text="Controller field");tree.heading("value",text="Value")
    tree.column("name",width=350);tree.column("value",width=160)
    for i,name in enumerate(FIELDS):tree.insert("","end",iid=str(i),values=(name,"—"))
    bar=ttk.Scrollbar(diag,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
    edit=ttk.LabelFrame(setup,text="Persistent settings — output disabled",padding=8);edit.pack(fill="x",pady=8)
    options=tuple(SETTINGS)+tuple(TUNING)
    selected=tk.StringVar(value=options[0]);value=tk.StringVar()
    ttk.Combobox(edit,textvariable=selected,values=options,state="readonly",width=35).pack(side="left")
    ttk.Entry(edit,textvariable=value,width=10).pack(side="left",padx=8)
    ttk.Label(setup,text="Values use the original factory units. Writes verify readback but require a power-cycle test to establish persistence.",wraplength=700).pack(anchor="w")
    def submit(fn,done,notice,allow_unhealthy=False):
        nonlocal pending
        if pending is not None:
            status.set("A serial operation is active; use the independent stop if needed.");return False
        if not healthy and not allow_unhealthy:
            status.set("Controller state unknown. Refresh or reconnect before writing.");return False
        status.set(notice)
        for b in controls:b.configure(state="disabled")
        stop_button.configure(state="normal")
        pending=(worker.submit(fn),done)
        return True
    def render_fields(data):
        for i,v in data.items():
            if i in variables:
                text=({0:"Disabled",1:"Enabled"}.get(v,str(v)) if i==24 else
                      {0:"No",1:"Yes"}.get(v,str(v)) if i==26 else show(i,v))
                variables[i].set(text)
    def read_full():
        data=c.report()
        inhibited=c.pc_inhibited() if c.abi==0x00010002 else None
        return data,inhibited
    def display_full(result):
        nonlocal healthy
        data,inhibited=result
        cache[:]=data
        for i,v in enumerate(data):tree.item(str(i),values=(FIELDS[i],show(i,v)))
        render_fields(dict(enumerate(data)))
        mode_choice.set(modes[data[0]])
        mode_readback.set("PC inhibit: "+("unsupported" if inhibited is None else "active" if inhibited else "released"))
        healthy=True
        status.set(c.interface+" — live read complete; fields sampled sequentially.")
    def refresh():
        submit(read_full,display_full,"Reading controller…",True)
    def read_monitor():
        data={i:c.query(i) for i in variables}
        inhibited=c.exchange(0x8d,[0xfc],4) if c.abi==0x00010002 else None
        if data[0] not in (0,1,2) or data[24] not in (0,1) or inhibited not in (None,0,1):
            raise IOError("Invalid controller monitor state")
        return data,inhibited
    def monitor_done(result):
        data,inhibited=result;render_fields(data)
        mode_readback.set("PC inhibit: "+("unsupported" if inhibited is None else "active" if inhibited else "released"))
    def copy():
        if not cache:return
        root.clipboard_clear();root.clipboard_append(report_text(cache))
        status.set("Last complete diagnostic snapshot copied. Not a live refresh.")
    def stop():
        nonlocal stop_queued
        if pending is not None:
            stop_queued=True
            status.set("Disable queued after active serial transaction. Use independent power removal for immediate stopping.");return
        stop_queued=False
        def work():
            c.stop_disable()
            return read_full()
        def done(result):
            display_full(result);status.set("Output disabled by controller readback. Independent stop still required.")
        submit(work,done,"Requesting output inhibit…",True)
    def select():
        mode=modes.index(mode_choice.get())
        def work():c.select_mode(mode);return read_full()
        def done(result):
            display_full(result);status.set("Mode readback matched. Output remains inhibited.")
        submit(work,done,"Applying inhibited mode change…")
    def enable():
        if not healthy or pending is not None:return
        if not messagebox.askyesno("Explicit output enable","Experimental firmware: confirm unloaded, secured motor, current-limited supply and independent power cutoff. Motor may energize or move. Continue?"):return
        def work():
            enabled=c.release_inhibit()
            return enabled,read_full()
        def done(result):
            enabled,full=result;display_full(full)
            status.set("Drive enabled (controller readback)." if enabled else "PC inhibit released; drive enable not confirmed. Check physical EN.")
        submit(work,done,"Requesting explicit enable…")
    def apply():
        if not healthy or pending is not None:return
        try:name=selected.get();v=int(value.get(),0)
        except ValueError:status.set("Enter an integer in the selected factory setting's range.");return
        if not messagebox.askyesno("Persistent write","Confirm output disabled and motor motion independently prevented. One write; no automatic retry. Continue?"):return
        def work():
            result=c.write_setting(name,v) if name in SETTINGS else c.write_tuning(name,v)
            return result,read_full()
        def done(result):
            actual,full=result;display_full(full)
            status.set("Readback matched: {}. Power-cycle persistence not yet verified.".format(actual))
        submit(work,done,"Applying setting and reading back…")
    def button(frame,label,fn,side="left"):
        b=ttk.Button(frame,text=label,command=fn);b.pack(side=side,padx=4);controls.append(b)
        return b
    mode_button=button(control,"Apply mode",select)
    enable_button=button(control,"Enable",enable)
    stop_button=button(control,"Disable output",stop,"right")
    button(edit,"Apply & read back",apply)
    button(header,"Refresh",refresh,"right")
    button(header,"Copy report",copy,"right")
    def close():
        nonlocal active
        if pending is not None:
            status.set("Serial operation still active. Use the independent stop if needed.");return False
        active=False
        worker.shutdown(wait=False)
        try:c.port.close()
        finally:
            root.destroy()
            if on_close:on_close()
        return True
    def confirm_close():
        if messagebox.askyesno("Disconnect","Closing this connection does not stop motor motion. Continue?"):close()
    ttk.Button(header,text="Disconnect",command=confirm_close).pack(side="right",padx=4)
    def pump():
        nonlocal pending,healthy,last_poll
        if not active:return
        if pending is not None and pending[0].done():
            future,done=pending;pending=None
            try:done(future.result())
            except Exception as exc:
                healthy=False;status.set("Controller state unknown: "+str(exc))
                for var in variables.values():var.set("—")
                mode_readback.set("PC inhibit: unknown")
            for b in controls:b.configure(state="normal")
            if not healthy or getattr(c,"abi",0)!=0x00010002:
                mode_button.configure(state="disabled");enable_button.configure(state="disabled")
            if stop_queued:stop()
        if pending is None and healthy and time.monotonic()-last_poll>=1.0:
            last_poll=time.monotonic()
            pending=(worker.submit(read_monitor),monitor_done)
        root.after(40,pump)
    root.factory_close=close
    if standalone:root.protocol("WM_DELETE_WINDOW",confirm_close)
    mode_button.configure(state="disabled");enable_button.configure(state="disabled")
    root.after_idle(refresh);root.after(40,pump)
    if standalone:root.mainloop()
    return root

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
