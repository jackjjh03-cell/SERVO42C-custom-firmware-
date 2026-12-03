"""Nonmodal contextual help; no motor commands or focus changes."""
import tkinter as tk

def attach(widget,text,delay=600):
    timer=[None];popup=[None]
    def hide(_=None):
        if timer[0] is not None:
            try:widget.after_cancel(timer[0])
            except tk.TclError:pass
            timer[0]=None
        if popup[0] is not None:
            try:popup[0].destroy()
            except tk.TclError:pass
            popup[0]=None
    def show():
        timer[0]=None
        if not widget.winfo_exists() or not widget.winfo_ismapped():return
        win=tk.Toplevel(widget);popup[0]=win
        win.withdraw();win.overrideredirect(True)
        label=tk.Label(win,text=text,justify="left",wraplength=360,
                       bg="#26313e",fg="#edf2f7",padx=9,pady=7,relief="solid",borderwidth=1)
        label.pack()
        win.update_idletasks()
        x=min(widget.winfo_rootx(),max(0,widget.winfo_screenwidth()-win.winfo_reqwidth()-8))
        y=widget.winfo_rooty()+widget.winfo_height()+5
        if y+win.winfo_reqheight()>widget.winfo_screenheight():y=max(0,widget.winfo_rooty()-win.winfo_reqheight()-5)
        win.geometry("+{}+{}".format(max(0,x),y));win.deiconify()
    def enter(_):
        hide();timer[0]=widget.after(delay,show)
    widget.bind("<Enter>",enter,add="+")
    for event in ("<Leave>","<ButtonPress>","<Unmap>","<Destroy>"):
        widget.bind(event,hide,add="+")
