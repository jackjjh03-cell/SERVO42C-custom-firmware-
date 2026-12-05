"""UI smoke with native extension mock; no hardware."""
import tkinter as tk
import _tkinter
from tkinter import messagebox,simpledialog
import json
import time, pathlib,sys,tempfile
from threading import Event
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]))
from studio.app import Studio
from studio import mode_profiles as modes
from studio.core.factory_motion import nominal_encoder_delta
from studio.core.factory_studio import FactoryClient
from test_studio_controller_extensions import Client
class Port:
    def __init__(self,events):self.events=events
    def close(self):self.events.append("close")
class Fake(Client):
    def __init__(self):
        super().__init__();self.events=[];self.port=Port(self.events);self.fail_stop=False;self.profile=0;self.asymmetric=False
        self.owner=1
    def stop_disable(self):
        self.events.append("disable")
        if self.fail_stop:raise IOError("test shutdown failure")
        self.inhibited=True;self.gates=0;self.motion=0;self.lease=0
    def release_inhibit(self,cancel):self.inhibited=False;self.gates=3;return True
    def select_mode(self,m):self.mode=m
    # Exercise the real host encoder, admission checks and A6 readback
    # before FD, not a stub that merely records GUI arguments.
    start_increment=FactoryClient.start_increment
    configure_profile=FactoryClient.configure_profile
    profile_config=FactoryClient.profile_config
    profiles_supported=FactoryClient.profiles_supported
    finite_supported=FactoryClient.finite_supported
    def query(self,i):
        if i in (42,43):return {42:2000,43:2100}[i]
        return super().query(i)
    def exchange(self,op,args,n):
        if op==0x8d and args==[0xfb]:return self.owner
        if op==0x8d and args[0] in (0xe8,0xe9,0xea):
            return {0xe8:0x43555231,0xe9:2048,0xea:2040}[args[0]]
        if op==0x3a:return 1 if self.gates else 2
        if op==0x8d and args==[0xec]:return 0x41535931 if self.asymmetric else 0xffffffff
        if op==0x8d and args==[0xf9]:return self.profile
        if op==0xa6:
            self.writes.append((op,args));self.profile=(args[0]<<8)|args[1];return 1
        # FD is recorded by Client.exchange; instant finite completion is
        # modeled here. The compiled firmware tests cover ISR progression.
        return super().exchange(op,args,n)

def main():
    root=tk.Tk();errors=[];root.report_callback_exception=lambda *a:errors.append(a)
    c=Fake();messagebox.askyesno=lambda *a,**k:True
    with tempfile.TemporaryDirectory() as folder:
        a=Studio(root,preferences_path=pathlib.Path(folder)/'prefs.json',native_opener=lambda _:c);a.port.set('COM12');a.connect_native()
        def wait(pred):
            deadline=time.monotonic()+8
            while not pred():
                # Observe each callback boundary. root.update() drains an
                # unbounded event queue and can consume a completed action
                # plus its next poll before the test sees the intermediate state.
                if not root.tk.dooneevent(_tkinter.DONT_WAIT):time.sleep(.005)
                if errors:raise AssertionError(errors)
                if time.monotonic()>deadline:raise AssertionError(a.message.get())
        wait(lambda:a.native and a.native.live and a.native.future is None)
        assert not c.writes
        # Locked active settings must be explained before the operator
        # attempts editing. Inactive PC profiles remain editable.
        p=a.native.pages
        assert "Display sleep (0=off, 1=on)" in p.fields
        assert "Settings locked" in p.setup_enable_note.get()
        for key in ("Microsteps (1–256)","EN (0=L, 1=H, 2=Hold)","Protection (1=on)"):
            assert str(p.system_rows[key][1].cget("state"))=="disabled"
        assert str(p.mode_rows["UART"]["Kp raw"][1].cget("state"))=="disabled"
        assert str(p.mode_rows["FOC"]["Kp raw"][1].cget("state"))=="normal"
        assert str(p.system_apply.cget("state"))=="disabled"
        p.navigate("Diagnostics");root.update()
        assert "Latest readback" in p.diagnostic_readback.get()
        # Routine cached fields must not flicker between two text labels.
        for i in (4,13,29,33,38):
            assert "(cached)" not in str(p.tree.item(p.ids[i],"values"))
        a.last_connection_error="test connection error"
        p.copy_error_button.invoke()
        copied=root.clipboard_get()
        assert "No active faults or warnings reported" in copied
        assert "Readback captured at" in copied
        assert "Last connection or Studio interface exception (may have cleared):" in copied
        assert "test connection error" in copied
        # Exercise the real clipboard path with a copied snapshot, not a
        # new device read or a hardware fault injection.
        live=a.native.live
        try:
            a.native.live=dict(live,data=dict(live["data"]),storage=1,calibration=1,warnings=["ADC test warning"])
            a.native.live["data"].update({26:1,34:2,39:3,35:0})
            p.copy_error_button.invoke()
            copied=root.clipboard_get()
            for label in ("Stall: 1","Encoder status: 2","Startup state: 3","Flash/storage fault: 1",
                          "Calibration fault: 1","Encoder LUT ready: not confirmed","Warning: ADC test warning"):
                assert label in copied,label
            a.native.live=None
            p.copy_error_button.invoke()
            assert "Controller state unknown; no current fault readback." in root.clipboard_get()
            assert "cached, not confirmed active" in root.clipboard_get()
        finally:a.native.live=live
        assert not c.writes
        p.navigate("Dashboard");root.update()
        assert not c.writes
        # A profile that changed on disk must not disable a standalone motor.
        c.owner=0
        wait(lambda:a.native.live and a.native.live["owner"]==0 and a.native.future is None)
        stops=c.events.count("disable")
        changed_profile=json.dumps({"schema":"native-mode-profiles-1","modes":{"UART":modes.factory_defaults()}})
        for content in ("invalid JSON",changed_profile):
            p.mode_file.write_text(content,encoding="utf-8")
            a.mode_choice.set("FOC");a.native.apply_mode()
            wait(lambda:a.native.future is None and "Mode change blocked" in a.message.get())
            assert a.native.live["verified"] and a.native.live["owner"]==0
            assert c.mode==2 and c.gates==3 and not c.inhibited and not c.writes
            assert c.events.count("disable")==stops
        p.mode_file.unlink()
        c.owner=1;a.mode_choice.set("UART")
        wait(lambda:a.native.live and a.native.live["owner"]==1 and a.native.future is None)
        # Real vector rendering in both graph locations, including popout.
        assert a.native.vector_history[-1][1:]==(48,-60)
        pages=a.native.pages
        a.graph_view.set("Current vector");a.native.graph();root.update()
        assert pages.vector_dashboard.winfo_ismapped()
        assert a.graph.vector_view is not None and a.graph.find_withtag("vector_arrow")
        assert a.graph.find_withtag("plot_strokes")
        pages.navigate("Response trace")
        pages.graph_tabs.select(list(pages.graph_options).index("Current vector"));root.update()
        opt=pages.graph_options["Current vector"]
        opt["vector_scale"].set("Fixed radius");opt["radius"].set("100")
        opt["trail"].set("Points");a.native.graph();root.update()
        assert pages.trace_canvas.vector_view[-1]==100
        assert "Magnitude" in pages.trace_stats.get()
        assert pages.graph_options["Position"]["scale"].get()=="Auto"
        pages.popout_graph("Current vector");root.update();a.native.graph()
        win,cv,_,_=pages.graph_popouts["Current vector"]
        assert cv.vector_view[-1]==100 and cv.find_withtag("vector_arrow")
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        a.graph_paused.set(True);a.native.freeze()
        assert a.native.vector_frozen==list(a.native.vector_history)
        a.graph_paused.set(False);a.native.freeze()
        pages.navigate("Dashboard");a.graph_view.set("Position");a.native.graph();root.update()
        assert not pages.vector_dashboard.winfo_manager()
        assert a.graph.vector_view is None
        assert not c.writes
        # Background polling must not swallow a button click. Block an
        # ordinary read at the serial boundary until the UI queues an action.
        entered=Event();release=Event();query=c.query
        def slow(i):
            if i==0 and not entered.is_set():
                entered.set();assert release.wait(3)
            return query(i)
        c.query=slow
        a.native.next_poll=0
        wait(lambda:a.native.kind=="poll" and entered.is_set())
        assert a.native.action("Read settings",lambda _:None,full=True)
        assert a.native.pending_action is not None
        release.set()
        wait(lambda:a.native.kind=="Read settings" and a.native.future is None)
        assert not c.writes
        c.query=query
        entered.clear();release.clear();c.query=slow;a.native.next_poll=0
        wait(lambda:a.native.kind=="poll" and entered.is_set())
        assert a.native.diagnostic_read("8D 07")
        assert a.native.pending_action[0]=="manual-read"
        release.set()
        wait(lambda:"8D 07 ->" in a.native.pages.diagnostic_result.get())
        assert not c.writes and a.native.pages.diagnostic_result.get()=="8D 07 -> 0x00000001 (1)"
        c.query=query
        a.native.pages.open_console();root.update()
        assert a.native.pages.console_window.winfo_exists() and not c.writes
        a.native.pages.console_window.destroy()
        a.native.disable();wait(lambda:c.inhibited and a.native.live and a.native.live['inhibit'] and a.native.future is None)
        assert "Settings locked" not in a.native.pages.setup_enable_note.get()
        assert str(a.native.pages.system_rows["Microsteps (1–256)"][1].cget("state"))=="normal"
        assert str(a.native.pages.system_rows["EN (0=L, 1=H, 2=Hold)"][1].cget("state"))=="readonly"
        assert str(a.native.pages.mode_rows["UART"]["Kp raw"][1].cget("state"))=="normal"
        # An OLED change made after the initial report must be captured
        # from fresh readback, not copied from stale cached configuration.
        query=c.query
        c.query=lambda i:2345 if i==21 else query(i)
        a.native.pages.capture_mode("UART")
        wait(lambda:a.native.future is None and a.native.pages.mode_vars["UART"]["Kp raw"].get()=="2345")
        assert not c.writes
        pages=a.native.pages
        assert pages.factory_readback[11].cget("text")=="25"
        assert pages.factory_readback[19].cget("text")=="65535"
        assert pages.mode_draft("FOC")==modes.factory_defaults()
        assert pages.mode_draft("OPEN")==modes.factory_defaults()
        pages.navigate("Motor setup");pages.setup_tabs.select(3);root.update()
        pages.mode_vars["UART"]["Kp raw"].set("2000")
        assert pages.setup_tabs.tab(3,"text")=="UART *"
        assert pages.mode_rows["UART"]["Kp raw"][0].cget("style")=="Edited.TLabel"
        assert pages.mode_rows["UART"]["Kp raw"][2].cget("text")=="2345"
        assert pages.mode_rows["UART"][ "Current index (0–12)" ][1].get()=="1200"
        assert pages.selected_editor()=="UART"
        pages.undo_button.invoke()
        assert pages.mode_vars["UART"]["Kp raw"].get()=="2345"
        assert pages.setup_tabs.tab(3,"text")=="UART"
        pages.redo_button.invoke()
        assert pages.mode_vars["UART"]["Kp raw"].get()=="2000"
        pages.undo_button.invoke()
        pages.mode_vars["UART"]["Kp raw"].set("2100")
        assert str(pages.redo_button.cget("state"))=="disabled"
        pages.defaults_button.invoke()
        assert pages.mode_vars["UART"]["Kp raw"].get()=="1638"
        assert pages.mode_vars["UART"]["PWM limit raw"].get()=="1080"
        pages.undo_button.invoke()
        assert pages.mode_vars["UART"]["Kp raw"].get()=="2100"
        pages.setup_tabs.select(2);root.update()
        pages.mode_vars["FOC"]["Kp raw"].set("1700")
        pages.defaults_button.invoke()
        assert pages.mode_vars["FOC"]["Kp raw"].get()=="1638"
        pages.undo_button.invoke();assert pages.mode_vars["FOC"]["Kp raw"].get()=="1700"
        pages.redo_button.invoke()
        assert pages.mode_draft("FOC")==modes.factory_defaults()
        pages.setup_tabs.select(3);root.update()
        pages.redo_button.invoke()
        assert pages.mode_vars["UART"]["Kp raw"].get()=="1638"
        assert pages.mode_draft("FOC")==modes.factory_defaults()
        # The shared footer targets the selected view, including OPEN.
        untouched_uart=pages.editor_values("UART")
        untouched_foc=pages.editor_values("FOC")
        pages.setup_tabs.select(1);root.update()
        assert pages.defaults_button.cget("text")=="Restore OPEN defaults"
        pages.mode_vars["OPEN"]["Kp raw"].set("1700")
        pages.defaults_button.invoke()
        assert pages.mode_vars["OPEN"]["Kp raw"].get()=="1638"
        pages.undo_button.invoke();assert pages.mode_vars["OPEN"]["Kp raw"].get()=="1700"
        pages.redo_button.invoke()
        assert pages.mode_vars["OPEN"]["Kp raw"].get()=="1638"
        assert pages.editor_values("UART")==untouched_uart
        assert pages.editor_values("FOC")==untouched_foc
        pages.setup_tabs.select(0);root.update()
        assert pages.defaults_button.cget("text")=="Restore System defaults"
        before=dict(pages.system_baseline)
        pages.fields["Microsteps (1–256)"].set("32")
        pages.undo_button.invoke()
        assert pages.fields["Microsteps (1–256)"].get()==str(before["Microsteps (1–256)"])
        pages.redo_button.invoke()
        assert pages.fields["Microsteps (1–256)"].get()=="32"
        pages.undo_button.invoke()
        pages.fields["Microsteps (1–256)"].set("64")
        pages.defaults_button.invoke()
        assert pages.fields["Microsteps (1–256)"].get()=="16"
        assert pages.fields["Protection (1=on)"].get()==str(before["Protection (1=on)"])
        pages.undo_button.invoke()
        assert pages.fields["Microsteps (1–256)"].get()=="64"
        pages.redo_button.invoke()
        assert pages.fields["Microsteps (1–256)"].get()=="16"
        assert pages.editor_values("UART")==untouched_uart
        assert pages.editor_values("FOC")==untouched_foc
        assert pages.mode_vars["OPEN"]["Kp raw"].get()=="1638"
        # A readback failure must preserve drafts while blocking a stale write.
        pages.fields["Microsteps (1–256)"].set("64")
        pages.invalidate_settings_baseline()
        assert pages.system_conflict and pages.system_baseline is None
        a.native.action("Test refresh",lambda _:None,full=True)
        wait(lambda:a.native.kind=="Test refresh" and a.native.future is None)
        assert pages.fields["Microsteps (1–256)"].get()=="64"
        assert pages.system_conflict and str(pages.system_apply.cget("state"))=="disabled"
        assert "System" in pages.unsaved_sections()
        pages.reload()
        wait(lambda:a.native.kind=="Read settings" and a.native.future is None)
        assert not pages.system_conflict and pages.fields["Microsteps (1–256)"].get()=="16"
        pages.navigate("Dashboard");root.update()
        assert not c.writes and not pages.mode_file.exists()
        pages.navigate("Motor setup");pages.setup_tabs.select(2);root.update()
        pages.profile_name_dialog=lambda *args:"Precision"
        pages.new_named("FOC")
        assert pages.profile_names["FOC"].get()=="Precision"
        pages.mode_vars["FOC"]["Kp raw"].set("1700");pages.save_mode("FOC")
        pages.profile_name_dialog=lambda *args:"Quiet"
        pages.new_named("FOC")
        assert pages.mode_vars["FOC"]["Kp raw"].get()=="1638"
        pages.profile_names["FOC"].set("Precision");pages.select_named("FOC")
        assert pages.mode_vars["FOC"]["Kp raw"].get()=="1700"
        assert pages.editor_values("UART")==untouched_uart
        assert not c.writes and not pages.mode_file.exists()
        assert pages.library_file.exists()
        a.open_motion_planner();root.update()
        assert pages.planner.frame.winfo_ismapped()
        assert a.workspace_book.select()==str(a.workspace_routes["Dashboard"][1])
        planner=pages.planner
        planner.native_distance.set(90);planner.native_rate.set(5);planner.native_ramp.set(4);planner.native_curve.set("S-curve")
        planner.refresh()
        assert planner.result["pulses"]==800
        assert sum(planner.result["schedule"])==800
        assert planner.canvas.find_withtag("plot_strokes")
        simpledialog.askstring=lambda *a,**k:"Bench jog"
        planner.save_preset()
        assert planner.preset_path.exists() and planner.presets["Bench jog"]["rate"]==5
        planner.default_preset();assert planner.native_distance.get()==10
        planner.preset_name.set("Bench jog");planner.load_preset()
        assert planner.result["pulses"]==800 and planner.native_curve.get()=="S-curve"
        assert not c.writes
        planner.use_native()
        assert a.rate.get()=="5" and pages.ramp.get()=="4" and pages.curve.get()=="S-curve"
        assert pages.increment_custom.get() and pages.increment_unit.get()=="Degrees" and float(pages.jog_distance.get())==90
        assert a.native.motion_choice.get()=="Increment" and not planner.frame.winfo_manager()
        assert not c.writes
        planner.kind.set("Design preview");planner.refresh()
        assert planner.result["kind"]=="design"
        assert str(planner.use_button.cget("state"))=="disabled"
        planner.design_curve.set("S-curve");planner.direction.set("Reverse")
        planner.inputs["Travel (rev)"][0].set("0.025")
        planner.refresh()
        assert planner.result["revolutions"]==-.025
        planner.inputs["Travel (rev)"][0].set("invalid")
        planner.refresh()
        assert planner.result is None and str(planner.export_button.cget("state"))=="disabled"
        planner.inputs["Travel (rev)"][0].set("0.5")
        planner.refresh()
        assert planner.result["revolutions"]==-.5
        planner.kind.set("Native preview");planner.refresh()
        assert planner.result["revolutions"]==-.25
        planner.direction.set("Forward");planner.refresh()
        assert not c.writes
        # Keep the applied graph parameters unchanged through actual jog dispatch.
        pages.navigate("Dashboard");root.update()
        a.mode_choice.set('UART');a.native.motion_choice.set('Increment');a.choose_mode();root.update()
        assert pages.jog_row.winfo_manager() and a.native.pages.curve_picker.winfo_manager()
        a.native.pages.navigate("Response trace");root.update()
        assert a.native.pages.trace_canvas.winfo_ismapped()
        assert a.display_unit is a.motion_unit
        # Layout is accessible on a shorter display and graph is a real canvas.
        root.geometry("850x560");root.update()
        a.native.pages.navigate("Dashboard");root.update()
        def fits_width(widget,area):
            return (widget.winfo_ismapped() and widget.winfo_width()>=widget.winfo_reqwidth() and
                    widget.winfo_rootx()+widget.winfo_width()<=area.winfo_rootx()+area.winfo_width())
        assert a.workspace_buttons["Dashboard"].instate(["selected"])
        assert fits_width(pages.decel_picker,a.dashboard_scroll)
        assert a.dashboard_scroll.yview()[1]<1
        a.dashboard_scroll.yview_moveto(1);root.update()
        assert a.dashboard_scroll.yview()[1]>.99
        a.dashboard_scroll.yview_moveto(0)
        pages.navigate("Diagnostics");root.update()
        assert a.workspace_buttons["Diagnostics"].instate(["selected"])
        assert fits_width(pages.copy_error_button,pages.frames["Diagnostics"])
        assert fits_width(pages.console_button,pages.frames["Diagnostics"])
        root.geometry("1100x780");root.update()
        a.native.pages.navigate("Response trace");root.update()
        pages.graph_tabs.select(list(pages.graph_options).index("Current feedback"));root.update()
        pages.graph_options["Current feedback"]["scale"].set("Include zero");a.native.graph()
        assert "min" in a.native.pages.trace_stats.get()
        assert a.native.pages.trace_canvas.trace_view is not None
        a.native.pages.navigate("Dashboard")
        a.native.motion_choice.set('Increment');a.choose_mode();root.update()
        assert pages.jog_row.winfo_manager() and pages.jog_distance_entry.winfo_manager() and pages.curve_picker.winfo_manager()
        assert a.dashboard_enable.cget("text")=="Enable"
        assert str(a.dashboard_enable.cget("state"))=="disabled"
        assert str(pages.setup_enable.cget("state"))=="disabled"
        before=list(c.writes)
        a.native.enable();assert c.writes==before
        pages.capture_mode("UART")
        wait(lambda:a.native.future is None and not pages.pending_controller_edits())
        assert str(pages.setup_enable.cget("state"))=="normal"
        assert pages.setup_enable.cget("text")==a.dashboard_enable.cget("text")
        pages.setup_enable.invoke();wait(lambda:a.native.live and a.native.live["data"][24] and a.native.future is None)
        assert a.dashboard_enable.cget("text")=="Disable"
        a.native.move_steps(-1);wait(lambda:a.native.kind=="Move" and a.native.future is None)
        assert c.writes[-2:]==[(0xa6,[2,4]),(0xfd,[5,0,0,3,32])]
        assert not any(op==0xf6 for op,args in c.writes)
        assert a.dashboard_enable.cget("text")=="Disable" and not c.inhibited
        # Stop while the worker is in move admission, before it can send FD.
        entered=Event();release=Event();identify=c.identify
        def pause_admission():
            if not entered.is_set():
                entered.set();assert release.wait(3)
            return identify()
        c.identify=pause_admission
        stops=c.events.count("disable");before=len(c.writes)
        a.native.move_steps(1)
        wait(lambda:entered.is_set() and a.native.kind=="Move")
        a.native.stop_motion();release.set()
        wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
        c.identify=identify
        assert c.writes[before:]==[(0xf6,[0]),(0xf7,[])]
        assert c.gates==3 and not c.inhibited and c.events.count("disable")==stops
        a.native.move_steps(1);wait(lambda:c.writes[-1]==(0xfd,[133,0,0,3,32]) and a.native.future is None)
        assert c.profile==0x0204
        # Bad edits must block jog buttons and direct dispatch, without UART writes.
        before=list(c.writes)
        pages.jog_distance.set("0.00001");root.update()
        assert str(a.dashboard_forward.cget("state"))=="disabled"
        a.native.move_steps(1);assert c.writes==before
        pages.jog_distance.set("90");a.rate.set("128");root.update()
        assert str(a.dashboard_forward.cget("state"))=="disabled"
        a.native.move_steps(-1);assert c.writes==before
        a.rate.set("5");root.update()
        assert str(a.dashboard_forward.cget("state"))=="normal"
        # Change the graph, then prove the next jog uses all new values.
        a.open_motion_planner();root.update()
        planner.native_distance.set(45);planner.native_rate.set(3);planner.native_ramp.set(2);planner.native_curve.set("Trapezoid")
        planner.refresh();assert planner.result["pulses"]==400
        before=list(c.writes);planner.use_native();assert c.writes==before
        a.native.move_steps(1);wait(lambda:c.writes[-1]==(0xfd,[131,0,0,1,144]) and a.native.future is None)
        assert c.writes[-2:]==[(0xa6,[1,2]),(0xfd,[131,0,0,1,144])]
        a.open_motion_planner();root.update()
        planner.native_decel.set("4");planner.refresh()
        before=list(c.writes)
        assert planner.result and str(planner.use_button.cget("state"))=="disabled"
        planner.use_native();assert c.writes==before and pages.decel.get()=="Same"
        c.asymmetric=True;c.independent_ramps=True
        wait(lambda:a.native.live and a.native.live["extension"].get("independent_ramps") and a.native.future is None)
        planner.refresh();assert str(planner.use_button.cget("state"))=="normal"
        planner.use_native();assert c.writes==before and pages.decel.get()=="4"
        a.native.move_steps(-1);wait(lambda:c.writes[-1]==(0xfd,[3,0,0,1,144]) and a.native.future is None)
        assert c.writes[-2:]==[(0xa6,[129,0x24]),(0xfd,[3,0,0,1,144])]
        pages.decel.set("Same")
        # The single Stop motion control also stops a finite trajectory
        # without disabling or re-enabling the position loop.
        c.motion=2
        wait(lambda:a.native.live and a.native.live["data"][25]==2 and a.native.future is None)
        stops=c.events.count("disable")
        a.dashboard_stop.invoke()
        wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
        assert c.writes[-1]==(0xf7,[]) and c.motion==0 and c.gates==3 and not c.inhibited
        assert c.events.count("disable")==stops
        # A missing FD acknowledgement is a different outcome. The move
        # could have started, so require one protective Disable and no replay.
        exchange=c.exchange;before=len(c.writes);stops=c.events.count("disable")
        def lose_move_reply(op,args,count):
            reply=exchange(op,args,count)
            if op==0xfd:
                c.motion=2
                raise IOError("lost finite move acknowledgement")
            return reply
        c.exchange=lose_move_reply
        a.native.move_steps(1)
        wait(lambda:c.inhibited and a.native.live and a.native.live["inhibit"] and a.native.future is None)
        c.exchange=exchange
        assert sum(op==0xfd for op,_ in c.writes[before:])==1
        assert c.events.count("disable")==stops+1 and not c.motion and not c.gates
        a.dashboard_enable.invoke()
        wait(lambda:a.native.live and a.native.live["data"][24] and a.native.future is None)
        # A finite move has no velocity lease. Lose mandatory telemetry
        # after a valid active-motion snapshot and require one inhibit.
        c.motion=2
        wait(lambda:a.native.live and a.native.live["data"][25]==2 and a.native.future is None)
        read=c.query;stops=c.events.count("disable");before=list(c.writes)
        failed=[False]
        def interrupted(i):
            if i==0 and not failed[0]:
                failed[0]=True;raise IOError("lost finite motion telemetry")
            return read(i)
        c.query=interrupted
        wait(lambda:c.inhibited and a.native.live and a.native.live["inhibit"] and a.native.future is None)
        c.query=read
        assert a.native.motion_choice.get()=="Increment", "Transient link loss discarded selected Jog mode"
        assert c.events.count("disable")==stops+1 and c.writes==before
        assert not c.motion and not c.gates
        # Recovery verifies a complete settings snapshot before re-enabling.
        wait(lambda:not pages.pending_controller_edits())
        a.dashboard_enable.invoke();wait(lambda:a.native.live and a.native.live["data"][24] and a.native.future is None)
        c.motion=2
        wait(lambda:a.native.live and a.native.live["data"][25]==2 and a.native.future is None)
        stops=c.events.count("disable")
        c.query=lambda i:(_ for _ in ()).throw(IOError("finite optional timeout")) if i==42 else read(i)
        wait(lambda:c.inhibited and a.native.live and a.native.live["inhibit"] and a.native.future is None)
        c.query=read
        assert a.native.motion_choice.get()=="Increment", "Partial telemetry discarded selected Jog mode"
        assert c.events.count("disable")==stops+1 and not c.motion and not c.gates
        assert a.dashboard_enable.cget("text")=="Enable" and not c.gates
        assert str(a.dashboard_forward.cget("state"))=="disabled"
        # Encoder coordinates are independent of the native hold rebase.
        # Simulate manual shaft displacement while inhibited and ensure
        # zero is retained, while the cancelled move target is cleared.
        a.native.zero()
        zero=a.native.origin;assert zero is not None
        old_encoder=c.encoder_sample
        c.encoder_sample=lambda mode:(time.monotonic(),zero+8192) if mode else None
        wait(lambda:a.native.live and a.native.position==zero+8192 and a.native.future is None)
        wait(lambda:not pages.pending_controller_edits())
        a.native.enable()
        wait(lambda:a.native.live and a.native.live["data"][24] and a.native.future is None)
        assert a.native.origin==zero and a.native.target is None
        assert a.native.position==zero+8192
        # Exercise the real absolute-position path using a fresh read and
        # the existing native packet encoder. At +45 degrees, +90 degrees
        # needs another +45 degrees / 400 pulses for this geometry.
        a.native.motion_choice.set("Absolute");a.choose_mode();root.update()
        first_move=len(c.writes)
        def absolute_sample(mode):
            pos=zero+8192
            for op,args in c.writes[first_move:]:
                if op==0xfd:
                    pulses=int.from_bytes(bytes(args[1:]),"big")
                    pos+=nominal_encoder_delta(pulses if args[0]&128 else -pulses,25,16)
            return (time.monotonic(),pos) if mode else None
        c.encoder_sample=absolute_sample
        a.motion_unit.set("Degrees");a.position.set("90");a.rate.set("3")
        a.native.absolute_move()
        wait(lambda:a.native.kind=="Move" and a.native.future is None)
        assert c.writes[-1]==(0xfd,[131,0,0,1,144])
        assert a.native.target==16384
        assert "Absolute target reached" in a.message.get()
        # A target already at the fresh encoder coordinate sends no packet.
        before=list(c.writes);a.position.set("90");a.native.absolute_move()
        wait(lambda:a.native.kind=="Move" and a.native.future is None)
        assert c.writes==before and a.native.target==16384
        # A multi-turn coordinate from +90 degrees must use one bounded FD,
        # not the old one-revolution restriction or an unintended extra move.
        a.position.set("810");a.native.absolute_move()
        wait(lambda:a.native.kind=="Move" and a.native.future is None)
        assert c.writes[-1]==(0xfd,[131,0,0,25,0])
        assert a.native.target==147456
        a.native.motion_choice.set("Velocity (continuous rotation)");a.choose_mode();root.update()
        a.native.disable()
        wait(lambda:c.inhibited and a.native.live and a.native.live["inhibit"] and a.native.future is None)
        c.encoder_sample=old_encoder
        a.rate.set("1");a.choose_mode();root.update()
        assert not a.increment_row.winfo_manager() and not a.native.pages.curve_picker.winfo_manager()
        assert a.native.pages.speed_entry.winfo_manager() and not a.native.pages.lease_entry.winfo_manager()
        assert [a.native.pages.editor_tabs[t] for t in a.native.pages.setup_tabs.tabs()]==['System','OPEN','FOC','UART']
        a.native.enable();wait(lambda:a.native.live and a.native.live['data'][24] and a.native.future is None)
        a.native.move_steps(1);wait(lambda:c.motion==1 and a.native.future is None)
        assert c.writes[-1]==(0xf6,[129])
        a.native.disable();wait(lambda:c.inhibited and a.native.live and a.native.live['inhibit'] and a.native.future is None)
        a.native.pages.navigate('Calibration');root.update();a.native.start_calibration();wait(lambda:a.native.cal_busy)
        assert c.state==1
        c.state=4;wait(lambda:not a.native.cal_busy and a.native.live and a.native.future is None)
        a.native.read_knots();wait(lambda:len(a.native.pages.knots)==200)
        assert pages.cal_canvas.find_withtag("plot_strokes")
        # Continuous movement cannot be interrupted by a long read action.
        a.native.pages.navigate('Dashboard');a.native.motion_choice.set('Velocity (continuous rotation)');a.choose_mode()
        a.native.enable();wait(lambda:a.native.live and a.native.live['data'][24] and a.native.future is None)
        a.native.move_steps(1);wait(lambda:a.native.velocity is not None and a.native.future is None)
        assert not a.native.action("Read settings",lambda _:None,full=True)
        assert a.dashboard_stop.winfo_ismapped()
        assert a.workspace_status.get()=="Continuous rotation active"
        # Stop, start in the opposite direction, and stop again without
        # a single inhibit or re-enable, including native state readback.
        stops=c.events.count("disable")
        a.dashboard_stop.invoke()
        wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
        assert c.gates==3 and not c.inhibited and c.motion==0 and c.lease==0
        assert c.writes[-1]==(0xf6,[0]) and c.events.count("disable")==stops
        a.native.move_steps(-1)
        wait(lambda:a.native.velocity is not None and a.native.future is None)
        a.dashboard_stop.invoke()
        wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
        assert c.gates==3 and not c.inhibited and c.motion==0
        # Text width alone must not move the jog controls. Exercise this
        # independently of any UART action using the actual platform font.
        root.update_idletasks()
        before_width=a.sidebar.winfo_width()
        previous_status=a.workspace_status.get()
        for status in ("Moving (UART)","Holding / ready (UART)","Continuous rotation active"):
            a.workspace_status.set(status);root.update_idletasks()
            assert a.sidebar.winfo_width()==before_width,(before_width,a.sidebar.winfo_width(),status)
        a.workspace_status.set(previous_status);root.update_idletasks()
        # Press/release a jog repeatedly, including a release before
        # an in-flight start finishes. Renewal must cease after release.
        a.native.motion_choice.set("Hold-to-jog");a.choose_mode()
        for direction in (1,-1):
            root.update();before_geometry=(a.dashboard_motion.winfo_height(),a.dashboard_forward.winfo_width(),a.dashboard_forward.winfo_rooty())
            assert a.native.hold_press(direction)=="break"
            wait(lambda:a.native.velocity is not None and a.native.future is None)
            root.update_idletasks()
            actual_geometry=(a.dashboard_motion.winfo_height(),a.dashboard_forward.winfo_width(),a.dashboard_forward.winfo_rooty())
            assert actual_geometry==before_geometry,(before_geometry,actual_geometry,a.sidebar.winfo_width(),a.workspace_status.get())
            assert a.native.hold_release()=="break"
            wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
            assert c.gates==3 and not c.inhibited and not c.motion
        assert a.native.hold_press(1)=="break"
        assert a.native.hold_release()=="break"
        wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
        assert c.gates==3 and not c.inhibited and not c.motion
        # Actual app handler used for button Leave / FocusOut must stop
        # without disarming, including when the press is still in flight.
        for direction in (-1,1):
            assert a.native.hold_press(direction)=="break"
            if direction<0:wait(lambda:a.native.velocity is not None and a.native.future is None)
            a.cancel_dashboard_press()
            wait(lambda:a.native.kind=="Hold release" and a.native.future is None)
            assert c.gates==3 and not c.inhibited and not c.motion and not c.lease
        assert c.events.count("disable")==stops
        a.native.motion_choice.set("Velocity (continuous rotation)");a.choose_mode()
        a.native.move_steps(1)
        wait(lambda:a.native.velocity is not None and a.native.future is None)
        # An untrustworthy active snapshot must revoke renewal and queue
        # a single explicit stop, not resume motion automatically.
        read=c.query
        c.query=lambda i:(_ for _ in ()).throw(IOError("optional timeout")) if i==42 else read(i)
        wait(lambda:c.inhibited and a.native.velocity is None and a.native.future is None)
        c.query=read
        assert c.events[-1]=='disable'
        # Disconnect during active motion: shutdown must be verified before
        # serial close; a failed shutdown must not silently drop the link.
        a.native.pages.navigate('Dashboard');a.mode_choice.set('UART');a.native.motion_choice.set('Velocity (continuous rotation)');a.choose_mode()
        a.native.enable();wait(lambda:a.native.live and a.native.live['data'][24] and a.native.future is None)
        a.native.move_steps(1);wait(lambda:c.motion==1 and a.native.future is None)
        c.fail_stop=True
        messagebox.askyesno=lambda title,*args,**kwargs:title!="Shutdown not confirmed"
        a.disconnect()
        wait(lambda:a.native and not a.native.close_pending and a.native.future is None)
        assert c.events[-1]=='disable' and 'close' not in c.events and c.gates==3
        c.fail_stop=False;a.disconnect();wait(lambda:a.native is None)
        assert c.events[-2:]==['disable','close'] and c.inhibited and not c.gates and not c.motion
        # Simulate loss of controller power / cable: a failed shutdown may
        # close only after explicit acknowledgement of independent cutoff.
        c.events.clear();c.inhibited=False;c.gates=3;c.fail_stop=True
        a.connect_native()
        wait(lambda:a.native and a.native.live and a.native.future is None)
        messagebox.askyesno=lambda *args,**kwargs:True
        a.disconnect();wait(lambda:a.native is None)
        assert c.events==['disable','close']
        assert c.gates==3 # Never treat an unverified shutdown as a valid state
        # Healthy stationary EN Hold: close without writing Disable.
        c.fail_stop=False;c.events.clear();c.inhibited=False;c.gates=3;c.motion=0
        original_query=c.query
        c.query=lambda i:2 if i==6 else original_query(i)
        a.connect_native()
        wait(lambda:a.native and a.native.live and a.native.future is None)
        a.disconnect();wait(lambda:a.native is None)
        assert c.events==['close'] and c.gates==3 and not c.inhibited
        assert isinstance(a.last_native_errors,tuple) and a.last_native_errors
        a.copy_connection_error()
        assert "cached, not confirmed active" in root.clipboard_get()
        assert "Readback from COM12 at" in root.clipboard_get()
        a.copy_diagnostics()
        assert "cached, not confirmed active" in root.clipboard_get()
        # Turning UART off locally loses readback, not the stationary hold.
        # Explicit consent can close the unavailable link without a write.
        c.events.clear();a.connect_native()
        wait(lambda:a.native and a.native.live and a.native.future is None)
        hold_query=c.query
        c.query=lambda i:(_ for _ in ()).throw(IOError("UART off")) if i==0 else hold_query(i)
        wait(lambda:a.native.live is None and a.native.lost_stationary_hold)
        assert "Serial link unknown. Table shows cached readback from" in a.native.pages.diagnostic_readback.get()
        a.disconnect();wait(lambda:a.native is None)
        assert c.events==['close'] and c.gates==3 and not c.inhibited
        c.query=original_query
        # The window manager close must take the same safe path as Disconnect
        # when Studio owns a running motor, including failed shutdown consent.
        c.fail_stop=False;c.events.clear();c.inhibited=False;c.gates=3;c.motion=0
        a.connect_native()
        wait(lambda:a.native and a.native.live and a.native.future is None)
        a.native.motion_choice.set("Velocity (continuous rotation)");a.choose_mode()
        a.native.move_steps(1)
        wait(lambda:a.native.velocity is not None and a.native.future is None)
        destroyed=[]
        root.bind("<Destroy>",lambda event:destroyed.append(True) if event.widget is root else None)
        c.fail_stop=True
        messagebox.askyesno=lambda title,*args,**kwargs:title!="Shutdown not confirmed"
        root.tk.call(root.protocol("WM_DELETE_WINDOW"))
        wait(lambda:a.native and not a.native.close_pending and a.native.future is None)
        assert not destroyed and c.gates==3 and 'close' not in c.events
        c.fail_stop=False
        root.tk.call(root.protocol("WM_DELETE_WINDOW"))
        wait(lambda:bool(destroyed))
        assert a.native is None and c.events[-2:]==['disable','close']
        assert c.inhibited and not c.gates and not c.motion and a.worker._shutdown
        a.worker.shutdown(wait=True)
    print('PASS: extended native Studio connection, jog, disable, calibration progress, knot readback and confirmed shutdown before disconnect or window close.')
def test_automatic_mode_switch():
    class Standalone(Fake):
        def __init__(self):
            super().__init__();self.owner=0;self.pin_active=True
        def release_inhibit(self,cancel):
            self.inhibited=False;self.gates=3 if self.pin_active else 0
            return bool(self.gates)
        def exchange(self,op,args,n):
            if op==0x8d and args==[0xfb]:return self.owner
            return super().exchange(op,args,n)
        def stop_disable(self):
            super().stop_disable();self.owner=1
        def select_mode(self,m):
            assert self.owner==1 and self.inhibited and self.gates==0
            self.events.append(("mode",m));super().select_mode(m)
    root=tk.Tk();c=Standalone()
    with tempfile.TemporaryDirectory() as folder:
        a=Studio(root,preferences_path=pathlib.Path(folder)/"prefs.json",native_opener=lambda _:c)
        errors=[];root.report_callback_exception=lambda *args:errors.append(args)
        def wait(pred):
            deadline=time.monotonic()+8
            while not pred():
                # Observe each callback boundary. root.update() drains an
                # unbounded event queue and can consume a completed action
                # plus its next poll before the test sees the intermediate state.
                if not root.tk.dooneevent(_tkinter.DONT_WAIT):time.sleep(.005)
                if errors:raise AssertionError(errors)
                if time.monotonic()>deadline:raise AssertionError(a.message.get())
        a.port.set("COM12");a.connect_native()
        wait(lambda:a.native and a.native.live and a.native.future is None)
        assert not c.events and not c.writes
        assert a.native.live["owner"]==0 and a.dashboard_enable.cget("text")=="Disable"
        assert str(a.mode_picker.cget("state"))=="readonly"
        messagebox.askyesno=lambda *args,**kwargs:(_ for _ in ()).throw(AssertionError("Unexpected mode confirmation"))
        a.mode_choice.set("FOC");a.choose_mode();root.update()
        assert str(a.apply_mode_button.cget("state"))=="normal"
        a.apply_mode_button.invoke()
        wait(lambda:c.mode==1 and a.native.live and a.native.live["data"][0]==1 and a.native.future is None)
        assert c.events[:2]==["disable",("mode",1)] and c.owner and c.inhibited and not c.gates
        assert a.dashboard_enable.cget("text")=="Enable"
        pages=a.native.pages;pages.navigate("Motor setup");root.update()
        assert str(pages.mode_switch["OPEN"].cget("state"))=="normal"
        pages.mode_switch["OPEN"].invoke()
        wait(lambda:c.mode==0 and a.native.live and a.native.live["data"][0]==0 and a.native.future is None)
        assert c.inhibited and not c.gates
        assert c.events[-2:]==["disable",("mode",0)]
        pages.mode_switch["UART"].invoke()
        wait(lambda:c.mode==2 and a.native.live and a.native.live["data"][0]==2 and a.native.future is None)
        assert c.gates==3 and not c.inhibited and c.motion==0
        assert a.dashboard_enable.cget("text")=="Disable"
        assert "hold confirmed" in a.message.get()
        pages.mode_switch["OPEN"].invoke()
        wait(lambda:c.mode==0 and a.native.live and a.native.live["data"][0]==0 and a.native.future is None)
        c.pin_active=False
        pages.mode_switch["UART"].invoke()
        wait(lambda:c.mode==2 and a.native.live and a.native.live["data"][0]==2 and a.native.future is None)
        assert not c.inhibited and c.gates==0 and c.motion==0
        assert a.dashboard_enable.cget("text")=="Disable"
        assert "waiting for physical EN" in a.message.get()
        assert "waiting for EN L" in a.workspace_status.get()
        c.pin_active=True;c.gates=3
        wait(lambda:a.native.live and a.native.live["data"][24]==1 and a.native.future is None)
        assert not c.inhibited and c.motion==0
        assert not any(op in (0xfd,0xf6,0xaa) for op,args in c.writes)
        messagebox.askyesno=lambda *args,**kwargs:True
        a.disconnect();wait(lambda:a.native is None)
        a.worker.shutdown(wait=True)
    root.destroy()
    print("PASS: mode Apply takes ownership automatically, verifies disabled output, and switches without extra confirmation.")
def test_failed_connection_report():
    root=tk.Tk()
    def fail(port):
        raise IOError("test serial open failure on "+port)
    with tempfile.TemporaryDirectory() as folder:
        a=Studio(root,preferences_path=pathlib.Path(folder)/"prefs.json",native_opener=fail)
        a.connect_native()
        a.copy_connection_error()
        assert "no serial port selected" in root.clipboard_get()
        a.port.set("COM12");a.connect_native()
        deadline=time.monotonic()+8
        while a.native is not None:
            if not root.tk.dooneevent(_tkinter.DONT_WAIT):time.sleep(.005)
            assert time.monotonic()<deadline,a.message.get()
        assert a.port.get()=="COM12"
        a.copy_connection_error()
        copied=root.clipboard_get()
        assert "test serial open failure on COM12" in copied
        assert "Traceback" in copied
        a.copy_diagnostics()
        copied=root.clipboard_get()
        assert "Serial port: COM12" in copied
        assert "test serial open failure on COM12" in copied
        a.worker.shutdown(wait=True)
    root.destroy()
    print("PASS: missing selection and failed connection reports retain COM port and native traceback.")

def test_readonly_power_cycle_recovery():
    # First handle is stale even though the selected COM port can open.
    # Only a newly opened handle can reply; recovery must send no writes.
    for mode in (0,1,2):
        root=tk.Tk();stale=Fake();fresh=Fake()
        stale.mode=fresh.mode=mode
        stale.query=lambda i:(_ for _ in ()).throw(IOError("simulated stale serial handle"))
        opened=[]
        def opener(port):
            opened.append(port)
            return stale if len(opened)==1 else fresh
        with tempfile.TemporaryDirectory() as folder:
            a=Studio(root,preferences_path=pathlib.Path(folder)/"prefs.json",native_opener=opener)
            a.port.set("COM12");a.connect_native()
            deadline=time.monotonic()+8
            while not (a.native and a.native.live and a.native.future is None):
                if not root.tk.dooneevent(_tkinter.DONT_WAIT):time.sleep(.005)
                assert time.monotonic()<deadline,a.message.get()
            assert opened==["COM12","COM12"]
            assert stale.events==["close"] and not stale.writes and not fresh.writes
            assert a.native.live["data"][0]==mode
            assert "simulated stale serial handle" in a.last_connection_error
            a.native.client=None
            a.worker.shutdown(wait=True)
        root.destroy()
    print("PASS: stale serial handle is reopened without writes in all three modes.")

if __name__=='__main__':
    main()
    test_automatic_mode_switch()
    test_failed_connection_report()
    test_readonly_power_cycle_recovery()
