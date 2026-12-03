"""Contextual help for Tk widgets, including read-only and disabled fields."""
import tkinter as tk

def attach(widget,text,delay=450):
    timer=None;popup=None
    root=widget.winfo_toplevel()
    # Do not use a focus-taking Toplevel. A small in-window overlay stays
    # above ordinary widgets without disturbing motion's focus-loss guard.
    def hide(_=None):
        nonlocal timer,popup
        if timer is not None:
            try:widget.after_cancel(timer)
            except tk.TclError:pass
            timer=None
        if popup is not None:
            try:popup.destroy()
            except tk.TclError:pass
            popup=None
    def show():
        nonlocal timer,popup
        timer=None
        if not widget.winfo_exists() or not widget.winfo_ismapped():return
        popup=tk.Label(root,text=text,justify="left",wraplength=350,
                       bg="#26313e",fg="#edf2f7",padx=9,pady=7,relief="solid",borderwidth=1)
        popup.update_idletasks()
        width=popup.winfo_reqwidth();height=popup.winfo_reqheight()
        x=widget.winfo_rootx()-root.winfo_rootx()
        y=widget.winfo_rooty()-root.winfo_rooty()+widget.winfo_height()+5
        if y+height>root.winfo_height():y-=widget.winfo_height()+height+10
        popup.place(x=max(0,min(x,root.winfo_width()-width-4)),y=max(0,y))
        popup.lift()
        # Overlay never captures keyboard focus or performs any action.
    def enter(_=None):
        nonlocal timer
        hide();timer=widget.after(delay,show)
    widget.bind("<Enter>",enter,add="+")
    widget.bind("<FocusIn>",enter,add="+")
    for event in ("<Leave>","<FocusOut>","<ButtonPress>","<Unmap>","<Destroy>"):
        widget.bind(event,hide,add="+")
    # Accessible explicit help for widgets that do not receive mouse events.
    widget.bind("<F1>",lambda _: (hide(),show(),"break")[-1],add="+")
    return hide
