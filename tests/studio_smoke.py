"""Graphical smoke test against the native C runtime fixture, under a display."""
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from studio import protocol as p, preferences
from studio.app import Studio
from studio.client import ControllerClient


class Pipe:
    def __init__(self, executable):
        self.proc=subprocess.Popen([executable,'--studio'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.fail=False
    def write(self, packet):
        if self.fail:raise OSError('Simulated cable removal')
        self.proc.stdin.write(packet.hex()+'\n');self.proc.stdin.flush();return len(packet)
    def read(self, size):return bytes.fromhex(self.proc.stdout.readline().strip())
    def close(self):
        self.proc.stdin.close();self.proc.wait(timeout=5);self.proc.stdout.close()


def main():
    with tempfile.TemporaryDirectory() as folder:
        root=tk.Tk();errors=[];ports=[]
        root.report_callback_exception=lambda *args:errors.append(args)
        def opener(device):
            port=Pipe(sys.argv[1]);ports.append(port);return ControllerClient(port)
        app=Studio(root,opener,Path(folder)/'prefs.json')
        def until(predicate):
            deadline=time.monotonic()+8
            while not predicate():
                root.update();time.sleep(.01)
                if errors:raise AssertionError(errors)
                if time.monotonic()>deadline:raise AssertionError('GUI transaction did not complete: '+app.message.get())
        try:
            root.update()
            def widgets(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from widgets(child)
            from tkinter import ttk
            primary=next(w for w in widgets(root) if isinstance(w,ttk.Button) and w.cget("text")=="Connect controller")
            primary.invoke();until(lambda:app.connected and app.snapshot is not None)
            assert app.connection_text.get()=='CONNECTED 0.1.30'
            assert not app.bench_tools.winfo_manager()
            app.open_diagnostic_guide();root.update()
            guide=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
            guide.destroy()
            assert app.mode_family.get()=='FOC'
            app.navigate_workspace("Dashboard");root.update()
            assert app.dashboard_motion.winfo_ismapped()
            assert app.dashboard_forward.winfo_ismapped() and app.dashboard_reverse.winfo_ismapped()
            assert str(app.dashboard_forward.cget("state"))=="disabled"
            assert str(app.dashboard_enable.cget("state"))=="disabled"
            assert str(app.arm_button).startswith(str(app.config_content)+".") and app.mode_picker.winfo_ismapped()
            assert "Hold" in app.increment_picker.cget("values")
            assert app.step_increment.get()=="10"
            app.navigate_workspace("Motor setup");root.update()
            assert app.motor_current_picker.winfo_ismapped() and app.arm_button.winfo_ismapped()
            assert len(app.settings_review.current)==5
            assert not hasattr(app,"motor_current_read")
            assert app.motor_current.get()==str(app.settings_review.current["Drive"][2])
            assert str(app.motor_current_picker.cget("state"))=="normal"
            assert app.motor_current is app.config_vars[3][2]
            assert app.motor_current_picker.master.master.master==app.config_content
            app.motor_current.set("400")
            assert "unapplied edit" in app.motor_current_status.get()
            assert app.config_vars[3][2].get()=="400"
            app.read_profile();until(lambda:"All settings read" in app.message.get() and app.future is None)
            assert app.config_display[("Motion",0)].get()
            app.config_display[("Motion",0)].set("60")
            assert app.config_vars[2][0].get()=="65536"
            app.config_vars[2][0].set("32768")
            assert app.config_display[("Motion",0)].get()=="30"
            app.motor_current.set("400")
            import studio.app as module
            module.messagebox.askyesno=lambda *args:True
            app.apply_configuration(False);until(lambda:"Configuration applied and verified in RAM" in app.message.get())
            assert app.settings_review.current["Drive"][2]==400
            assert "3000" in app.motor_current_picker.cget("values")
            before=app.settings_review.current["Drive"]
            app.motor_current.set("3000");app.apply_configuration(False)
            until(lambda:"Configuration applied and verified in RAM" in app.message.get() and app.settings_review.current["Drive"][2]==3000)
            assert app.settings_review.current["Drive"]==before[:2]+(3000,)+before[3:]
            app.motor_current.set("1200");app.apply_configuration(True)
            until(lambda:"Configuration verified and saved" in app.message.get())
            assert app.settings_review.current["Drive"][2]==1200
            app.read_profile();until(lambda:"All settings read" in app.message.get())
            app.config_display[("Motion",0)].set("60")
            app.apply_configuration(True);until(lambda:"Configuration verified and saved" in app.message.get())
            assert app.settings_review.current["Motion"][0]==65536
            app.use_motor_current_for_calibration();until(lambda:app.cal_current.get()=="1200")
            app.check_calibration();until(lambda:app.cal_ready_limit==1200)
            assert app.cal_ready_limit==1200
            app.navigate_workspace("Travel limits")
            assert app.workspace_book.select()==str(app.diagnostics_page[1])
            app.navigate_workspace("Diagnostics");root.update()
            assert app.console_panel.winfo_ismapped()
            app.console_panel.command.set("GET_DRIVE")
            app.console_panel.send()
            until(lambda:"Console GET_DRIVE:" in app.console_panel.command_result.get())
            assert "1200" in app.console_panel.command_result.get()
            app.console_panel.view.set("Console");app.console_panel.hex.set(True)
            app.console_panel.refresh()
            assert "GET_DRIVE" in app.console_panel.text.get("1.0","end")
            assert "HEX A5 5A" in app.console_panel.text.get("1.0","end")
            assert not app.send_console("SET_RATE 0 0",False)
            app.open_console();root.update()
            assert app.console_window.winfo_exists()
            app.console_window.destroy();root.update()
            app.navigate_workspace("Dashboard")
            # Exercise diagnostic-only navigation without issuing any writes.
            saved=app.recovery
            app.recovery="Diagnostic firmware";app.refresh_workspace()
            assert str(app.workspace_buttons["Dashboard"].cget("state"))=="disabled"
            assert app.workspace_book.select()==str(app.diagnostics_page[1])
            assert app.diagnostics_page[2].select()==str(app.diagnostics_page[3])
            app.navigate_workspace("Dashboard")
            assert app.workspace_book.select()==str(app.diagnostics_page[1])
            app.recovery=saved;app.refresh_workspace()
            assert str(app.workspace_buttons["Dashboard"].cget("state"))=="normal"
            app.navigate_workspace("Dashboard")
            app.navigate_workspace("Dashboard");root.update()
            assert app.mode_picker.winfo_ismapped()
            assert not hasattr(app,"setup_uart_picker")
            for mode in (5,1,2,3,4,0):
                app.mode_choice.set(module.MODE_LABELS[mode]);app.choose_mode()
                assert app.motion_panels[mode].grid_info()
                assert bool(app.increment_row.winfo_manager())==(mode==1)
                assert not app.motion_buttons[2] and not app.motion_buttons[3]
                assert not app.config_sections["PID"].winfo_manager()
                assert all(not panel.grid_info() for key,panel in app.motion_panels.items() if key!=mode)
                assert all(str(button.cget("state"))=="disabled" for button in app.motion_buttons[mode])
                if mode!=0:assert str(app.arm_button.cget("state"))=="disabled"
                if mode!=app.snapshot[0]["mode"]:
                    app.apply_operating_mode()
                    until(lambda:app.snapshot[0]["mode"]==mode and app.future is None)
                if mode in (0,4,5):
                    calls=[];original=app.arm
                    try:
                        app.arm=lambda:calls.append(mode)
                        app.enable_pc_control();assert calls==[mode]
                        assert app.dashboard_enable.cget("text")=="Enable motor"
                    finally:app.arm=original
                if mode in (2,3):
                    calls=[];original=app.quick_motion
                    try:
                        app.quick_motion=lambda m,d:calls.append((m,d))
                        app.step_increment.set("Hold") # Hidden position selection must not consume clicks.
                        app.dashboard_jog(-1);app.dashboard_jog(1)
                        assert calls==[(mode,-1),(mode,1)]
                    finally:app.quick_motion=original;app.step_increment.set("10")
            app.navigate_workspace("Dashboard")
            app.open_calibration();until(lambda:app.cal_checks is not None)
            assert app.cal_tree.get_children()
            # Cached blockers must not disable the live-preflight entry point.
            # Actual CAL_START remains guarded by fresh firmware checks.
            assert str(app.cal_start_button.cget('state'))=='normal'
            app.reset_readiness("Stale snapshot")
            assert str(app.cal_start_button.cget('state'))=='normal'
            app.check_calibration();until(lambda:app.cal_checks is not None)
            app.copy_diagnostics();until(lambda:'Diagnostics copied' in app.message.get())
            assert 'OpenSERVO42C Studio diagnostic report' in root.clipboard_get()
            assert 'Live controller readings:' in root.clipboard_get()
            assert 'Last displayed readiness' in root.clipboard_get()
            assert 'Calibration readiness (firmware):' in root.clipboard_get()
            assert 'BLOCKED  Current feedback' in root.clipboard_get()
            app.calibration_page[0].select(0)
            assert not app.command(p.SET_PID,2048,32,64,2,0)
            assert 'Check command values' in app.message.get()
            app.command(p.SET_PID,2048,32,64,2,500);until(lambda:app.future is None and app.pending is None)
            assert app.snapshot[1]['flags']&p.RUN_SOFTWARE_HOLD
            app.submit(lambda c:c.read(p.GET_PID),lambda values:app.fill(app.config_vars[1],values))
            until(lambda:app.config_vars[1][0].get()=='2048')
            # Display every tab, and all four graph modes with live history.
            notebook=next(w for w in root.winfo_children() if w.winfo_class()=='TNotebook')
            assert [notebook.tab(t,"text") for t in notebook.tabs()]==["Dashboard","Motor setup","Tuning","Advanced"]
            def visit(book):
                for tab in book.tabs():
                    book.select(tab);root.update()
                    for child in book.nametowidget(tab).winfo_children():
                        if child.winfo_class()=="TNotebook":visit(child)
            visit(notebook)
            assert app.metric_vars[3].get()=="—"  # Fixture has no calibrated angle.
            app.config_vars[3][0].set("16");app.config_vars[3][5].set("25");app.travel_per_rev.set("8")
            assert "3,200" in app.drive_summary_text.get() and "400.0000" in app.drive_summary_text.get()
            notebook.select(0);root.update()
            app.history.extend([(1,10,15,100,200),(2,13,18,-30,450)])
            app.graph_range.set('10 s')
            for view in preferences.VIEWS:
                app.graph_view.set(view);app.draw_graph();root.update()
                assert view in app.graph_caption.get()
            app.graph_paused.set(True);app.toggle_graph();assert app.frozen_history
            app.clear_history();assert not app.history and not app.graph_paused.get()
            ports[-1].fail=True;until(lambda:app.link_uncertain)
            assert not app.submit(lambda c:c.write(p.MOVE_ABS,10))
            assert app.connection_text.get()=='LINK LOST / UNKNOWN'
            assert str(app.arm_button.cget('state'))=='disabled'
            assert 'LINK LOST' in app.workspace_status.get()
            # Reconnect directly from LINK LOST; no restart or disconnect prerequisite.
            old_port=ports[-1];previous_error=app.last_diagnostic_error
            app.connect();until(lambda:app.connected and not app.link_uncertain and app.snapshot is not None and len(ports)==2)
            assert old_port.proc.poll() is not None
            assert app.last_diagnostic_error==previous_error
            assert not app.cal_active and not app.lut_active
            # Disconnect while a poll owns the worker, then connect again.
            import studio.app as module
            module.messagebox.askyesno=lambda *args:True
            app.submit(lambda c:(time.sleep(.15),c.status()),quiet=True,internal=True)
            app.disconnect();until(lambda:not app.connected and app.future is None)
            assert app.connection_text.get()=='DISCONNECTED'
            app.connect();until(lambda:app.connected and app.snapshot is not None)
            assert len(app.settings_review.current)==5
            assert all(var.get() for group in app.config_vars for var in group)
            app.close()
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                root.update();time.sleep(.01)
                if not app.connected and app.future is None:break
            assert not errors,errors
            assert preferences.load(Path(folder)/'prefs.json')['graph_view']=='Load'
            print('Studio graphical/runtime smoke test passed')
        finally:
            app.worker.shutdown(wait=True)
            for port in ports:
                if port.proc.poll() is None:port.close()
            try:root.destroy()
            except tk.TclError:pass


if __name__=='__main__':main()
