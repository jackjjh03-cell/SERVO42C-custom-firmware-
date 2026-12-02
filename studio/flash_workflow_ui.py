"""One offline workflow for backup, application update and flash verification."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from .flash_workflow import FlashSession,launch_programmer

def open_workflow(app):
    if app.native is not None or app.connected or app.future is not None:
        app.message.set("Disconnect Studio before opening Firmware update.");return
    try:session=FlashSession()
    except (OSError,ValueError) as exc:
        messagebox.showerror("Firmware package unavailable",str(exc),parent=app.root);return
    win=tk.Toplevel(app.root);win.title("Firmware update / recovery");win.transient(app.root)
    win.geometry("720x550");win.minsize(620,460);win.grab_set()
    body=ttk.Frame(win,padding=12);body.pack(fill="both",expand=True)
    status=tk.StringVar(value="Validate two independent full 64 KiB reads before programming.")
    backups=[tk.StringVar(),tk.StringVar()]
    post=tk.StringVar()
    ttk.Label(body,text="HC32L130 firmware update",style="Heading.TLabel").pack(anchor="w")
    ttk.Label(body,text="Keep motor power disconnected. Use the same board for every read. Studio never erases, programs or boots the controller.",wraplength=650).pack(anchor="w",pady=5)
    ttk.Label(body,text="Build: "+str(session.manifest.get("integration_commit")),wraplength=650).pack(anchor="w")
    def choose(var,title):
        path=filedialog.askopenfilename(parent=win,title=title,filetypes=[("Full flash read","*.hex *.bin"),("All files","*")])
        if path:var.set(path)
    def line(parent,label,var,title):
        row=ttk.Frame(parent);row.pack(fill="x",pady=3)
        ttk.Label(row,text=label,width=13).pack(side="left")
        ttk.Entry(row,textvariable=var).pack(side="left",fill="x",expand=True,padx=4)
        ttk.Button(row,text="Browse",command=lambda:choose(var,title)).pack(side="right")
    before=ttk.LabelFrame(body,text="1. Validate original backups",padding=8);before.pack(fill="x",pady=5)
    for i,var in enumerate(backups,1):line(before,"Read "+str(i),var,"Independent full pre-flash backup "+str(i))
    def reset(*_):
        session.backup=None;session.result=None
        verify_button.configure(state="disabled");copy_button.configure(state="disabled")
        status.set("Backups changed; validate them again.")
    def check():
        try:
            result=session.check_backups(*(v.get() for v in backups))
        except (OSError,ValueError) as exc:
            reset();status.set(str(exc));return
        copy_button.configure(state="normal");verify_button.configure(state="normal")
        status.set("Backups match. Reserved region SHA-256: "+result["reserved_sha256"])
    ttk.Button(before,text="Validate both reads",command=check).pack(anchor="w")
    middle=ttk.LabelFrame(body,text="2. Program the application using HDSC ISP",padding=8);middle.pack(fill="x",pady=5)
    ttk.Label(middle,text="Select HC32L130F8UA in your external programmer. Program only the matched application; do not mass erase or write reserved pages. Stay in ISP for verification.",wraplength=650).pack(anchor="w")
    def launch():
        if app.native is not None or app.connected or app.future is not None:
            status.set("Disconnect Studio first.");return
        path=filedialog.askopenfilename(parent=win,title="Select installed HDSC/XHSC ISP executable",filetypes=[("Windows executable","*.exe")])
        if not path:return
        try:launch_programmer(path)
        except (OSError,ValueError) as exc:status.set(str(exc));return
        status.set("External programmer opened. All programming remains manual.")
    def copy():
        try:path=session.application_path()
        except (OSError,ValueError) as exc:
            status.set(str(exc));return
        win.clipboard_clear();win.clipboard_append(str(path))
        status.set("Matched application path copied. No programming command sent.")
    bar=ttk.Frame(middle);bar.pack(fill="x",pady=3)
    ttk.Button(bar,text="Open HDSC ISP",command=launch).pack(side="left")
    copy_button=ttk.Button(bar,text="Copy application HEX path",command=copy,state="disabled");copy_button.pack(side="left",padx=5)
    after=ttk.LabelFrame(body,text="3. Verify full readback before boot",padding=8);after.pack(fill="x",pady=5)
    line(after,"Post-flash",post,"Full independent post-flash read")
    def verify():
        try:result=session.verify(post.get())
        except (OSError,ValueError) as exc:
            status.set(str(exc));return
        status.set(("PASS: all application and reserved bytes match. " if result["matches"] else "FAILED — do not boot. ")+
                   "Application differences: {}; reserved differences: {}. Byte verification only.".format(result["application_differences"],result["reserved_differences"]))
    verify_button=ttk.Button(after,text="Verify readback",command=verify,state="disabled");verify_button.pack(anchor="w")
    ttk.Label(body,textvariable=status,wraplength=650,justify="left").pack(fill="x",pady=8)
    ttk.Button(body,text="Close",command=win.destroy).pack(anchor="e")
    for v in backups:v.trace_add("write",reset)
    return win
