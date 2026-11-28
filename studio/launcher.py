"""Windowed Windows launcher with a startup error log."""
import traceback
from . import preferences

def main():
    try:
        from .app import main as run
        run()
    except Exception:
        details=traceback.format_exc()
        location=preferences.path().with_name('startup-error.log')
        try:
            location.parent.mkdir(parents=True,exist_ok=True)
            location.write_text(details,encoding='utf-8')
        except OSError:
            pass
        try:
            import tkinter as tk
            from tkinter import messagebox
            root=tk.Tk();root.withdraw()
            messagebox.showerror('Studio could not start',details+'\n\nLog: '+str(location))
            root.destroy()
        except Exception:
            pass

if __name__=='__main__':main()
