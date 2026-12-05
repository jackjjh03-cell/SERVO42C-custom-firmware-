"""Tk diagnostic console. View/filter state independent from capture."""
import tkinter as tk
from tkinter import ttk,filedialog
from . import theme
from . import traffic,console

class ConsolePanel(ttk.Frame):
    def __init__(self,parent,app,popup=False):
        super().__init__(parent,padding=5)
        self.app=app;self.log=app.traffic;self.last=-1;self.job=None;self.visible_ids=()
        self.view=tk.StringVar(value="Important");self.search=tk.StringVar()
        self.hex=tk.BooleanVar(value=False);self.paused=tk.BooleanVar(value=False)
        self.follow=tk.BooleanVar(value=True);self.command=tk.StringVar(value="GET_DRIVE")
        self.allow_write=tk.BooleanVar(value=False);self.note=tk.StringVar(value="Capture runs even when the console is closed or paused.")
        top=ttk.Frame(self);top.pack(fill="x")
        ttk.Label(top,text="Traffic").pack(side="left")
        ttk.Combobox(top,textvariable=self.view,values=traffic.FILTERS,state="readonly",width=17).pack(side="left",padx=3)
        ttk.Label(top,text="Find").pack(side="left",padx=(5,0))
        ttk.Entry(top,textvariable=self.search,width=13).pack(side="left",fill="x",expand=True,padx=3)
        ttk.Checkbutton(top,text="HEX",variable=self.hex).pack(side="left")
        ttk.Checkbutton(top,text="Pause",variable=self.paused).pack(side="left")
        ttk.Checkbutton(top,text="Follow",variable=self.follow).pack(side="left")
        body=ttk.Frame(self);body.pack(fill="both",expand=True,pady=4)
        self.text=tk.Text(body,height=7,wrap="none",background=theme.PLOT,foreground="#d8e2f0",insertbackground="#fff",font=("TkFixedFont",9),state="disabled")
        y=ttk.Scrollbar(body,orient="vertical",command=self.text.yview)
        x=ttk.Scrollbar(body,orient="horizontal",command=self.text.xview)
        self.text.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        y.pack(side="right",fill="y");x.pack(side="bottom",fill="x");self.text.pack(side="left",fill="both",expand=True)
        for name,color in (("TX","#8bbaf6"),("RX","#9cdbaf"),("ERROR","#ff9993"),("EVENT","#f0c483"),("BYTES","#aab6c6")):self.text.tag_configure(name,foreground=color)
        actions=ttk.Frame(self);actions.pack(fill="x")
        ttk.Button(actions,text="Copy filtered",command=self.copy).pack(side="left")
        ttk.Button(actions,text="Save all log",command=self.save).pack(side="left",padx=3)
        ttk.Button(actions,text="Clear log",command=self.clear).pack(side="left")
        if not popup:ttk.Button(actions,text="Open large console",command=app.open_console).pack(side="right")
        command=ttk.Frame(self);command.pack(fill="x",pady=(4,0))
        ttk.Label(command,text="Command").pack(side="left")
        self.entry=ttk.Combobox(command,textvariable=self.command,values=console.COMMANDS,width=27)
        self.entry.pack(side="left",fill="x",expand=True,padx=4)
        self.entry.bind("<Return>",lambda _:self.send())
        self.send_button=ttk.Button(command,text="Send",command=self.send,style="Primary.TButton");self.send_button.pack(side="left")
        ttk.Checkbutton(command,text="Allow writes",variable=self.allow_write).pack(side="left",padx=3)
        ttk.Label(self,textvariable=self.note,wraplength=720).pack(anchor="w")
        ttk.Label(self,text="Examples: STATUS  |  GET_FAILURE  |  0x1c  |  SET_RATE 0 0. Native integer units; managed operations use their own controls.",wraplength=720).pack(anchor="w")
        self.command_result=tk.StringVar(value="")
        ttk.Label(self,textvariable=self.command_result,wraplength=720).pack(anchor="w")
        for v in (self.view,self.search,self.hex,self.paused):v.trace_add("write",self.changed)
        self.bind("<Destroy>",self.destroyed,add="+")
        self.tick()
    def destroyed(self,event):
        if event.widget is self and self.job is not None:
            self.after_cancel(self.job);self.job=None
    def changed(self,*_):
        self.last=-1;self.visible_ids=()
        if not self.paused.get():self.refresh()
    def refresh(self):
        rows,evicted,important_evicted,version=self.log.snapshot()
        if version==self.last:return
        self.last=version
        selected=list(traffic.select(rows,self.view.get(),self.search.get()))
        visible=selected[-400:];ids=tuple(e.index for e in visible)
        if ids!=self.visible_ids:
            self.visible_ids=ids
            previous=self.text.yview()[0];horizontal=self.text.xview()[0]
            self.text.configure(state="normal");self.text.delete("1.0","end")
            for e in visible:
                self.text.insert("end",traffic.describe(e,self.hex.get())+"\n","ERROR" if e.error else e.kind)
            self.text.configure(state="disabled")
            if self.follow.get():self.text.see("end")
            else:self.text.yview_moveto(previous);self.text.xview_moveto(horizontal)
        elif not ids:
            self.text.configure(state="normal");self.text.delete("1.0","end");self.text.configure(state="disabled")
        self.note.set("Showing {} of {} matching | retained {} | ring evictions {} / {}. Save all includes raw bytes.".format(min(400,len(selected)),len(selected),len(rows),evicted,important_evicted))
    def tick(self):
        if self.winfo_ismapped() and not self.paused.get():self.refresh()
        ready=self.app.connected and not self.app.link_uncertain and not getattr(self.app,"cal_active",False) and not getattr(self.app,"lut_active",False)
        self.send_button.configure(state="normal" if ready else "disabled")
        self.job=self.after(500,self.tick)
    def send(self):
        if self.app.send_console(self.command.get(),self.allow_write.get(),self.result):
            self.command_result.set("Command queued/sent; inspect response.")
        else:self.command_result.set(self.app.message.get())
    def result(self,value):
        if self.winfo_exists():self.command_result.set(value)
    def copy(self):
        text=traffic.export(self.log,self.view.get(),self.search.get(),hex_data=self.hex.get())
        self.clipboard_clear();self.clipboard_append(text);self.app.message.set("Filtered serial log copied.")
    def save(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension=".txt",initialfile="SERVO42C-serial-log.txt",filetypes=[("Text log","*.txt")])
        if not path:return
        try:
            with open(path,"w",encoding="utf-8") as handle:handle.write(traffic.export(self.log)+"\n")
        except OSError as exc:self.app.message.set("Serial log save failed: "+str(exc));return
        self.app.message.set("Serial traffic saved. Review before sharing.")
    def clear(self):
        from tkinter import messagebox
        if messagebox.askyesno("Clear captured traffic","Clear the retained serial log? Capture will continue.",parent=self):
            self.log.clear();self.changed()
