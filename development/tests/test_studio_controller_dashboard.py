import unittest
from studio.controller_dashboard import read_snapshot, signed32, package_build_info, SnapshotCancelled, confirm_shutdown
from threading import Event
from pathlib import Path
from tempfile import TemporaryDirectory

class Fake:
    abi=0x00010004
    def __init__(self):
        self.requests=[];self.mode=1;self.drive=0;self.bad=False
    def query(self,i):
        self.requests.append(("query",i))
        return {0:self.mode,7:1,19:65535,24:self.drive,35:1,36:1,37:1}.get(i,0)
    def report(self):return [self.query(i) for i in range(45)]
    def exchange(self,op,args,n):
        assert op==0x8d and n==4
        self.requests.append(("read",args[0]))
        return 2 if self.bad else 0
    def calibration_fault(self):return False
    def encoder_sample(self,mode):return (1.0,65536) if mode else None

class ControllerTests(unittest.TestCase):
    def test_drive_demand_display_uses_native_pid_limit(self):
        from studio.controller_dashboard import drive_demand_display
        def snapshot(value,mode=2,drive=1,gates=3,inhibit=0):
            return {"data":{0:mode,24:drive,32:value},"inhibit":inhibit,"extension":{"gates":gates}}
        self.assertEqual(drive_demand_display(snapshot(84)),("1.1%","84 / 8,000 raw"))
        self.assertEqual(drive_demand_display(snapshot((1<<32)-4000)),("50.0%","-4,000 / 8,000 raw"))
        self.assertEqual(drive_demand_display(snapshot(-4000)),("50.0%","-4,000 / 8,000 raw"))
        self.assertEqual(drive_demand_display(snapshot(8000)),("100.0%","8,000 / 8,000 raw"))
        self.assertEqual(drive_demand_display(snapshot(0)),("0.0%","0 / 8,000 raw"))
        self.assertEqual(drive_demand_display(snapshot(8001)),("—","Demand out of range"))
        self.assertEqual(drive_demand_display(snapshot(None)),("—","Demand unavailable"))
        self.assertEqual(drive_demand_display(snapshot(84,mode=0)),("—","Not used in OPEN"))
        self.assertEqual(drive_demand_display(snapshot(84,drive=0)),("—","Output disabled"))
        self.assertEqual(drive_demand_display(snapshot(84,inhibit=1)),("—","Output disabled"))
        self.assertEqual(drive_demand_display(snapshot(84,gates=0)),("—","Output unconfirmed"))
        self.assertEqual(drive_demand_display(None),("—","PID max 8,000 raw"))

    def test_full_and_monitor_no_write(self):
        c=Fake()
        self.assertEqual(len(read_snapshot(c,True)["data"]),45)
        snap=read_snapshot(c)
        self.assertEqual(snap["sample"],(1.0,65536))
        self.assertEqual(snap["data"][24],0)
        self.assertTrue(all(kind in ("query","read") for kind,_ in c.requests))
        c.mode=0
        self.assertIsNone(read_snapshot(c)["sample"])
    def test_startup_diagnostics_suppress_position_and_keep_readback(self):
        from studio.diagnostics import native_error_lines
        for state,detail in ((0x82,"requires a valid encoder calibration"),
                             (0x86,"Press and release Enter on the controller")):
            with self.subTest(state=state):
                c=Fake();query=c.query
                c.query=lambda i:state if i==39 else query(i)
                snap=read_snapshot(c,full=True)
                self.assertTrue(snap["verified"])
                self.assertIsNone(snap["sample"])
                self.assertEqual(snap["data"][39],state)
                self.assertTrue(any(detail in text for text in native_error_lines(snap)))
    def test_monitor_cache_never_replaces_motion_or_encoder_checks(self):
        from studio.controller_dashboard import SLOW_MONITOR_FIELDS
        c=Fake()
        before=read_snapshot(c,True)
        c.requests.clear()
        snap=read_snapshot(c,settings_cache=before["data"],monitor=True)
        self.assertEqual(set(snap["cached_fields"]),set(SLOW_MONITOR_FIELDS))
        self.assertFalse(set(("query",i) for i in SLOW_MONITOR_FIELDS)&set(c.requests))
        for i in (0,3,5,6,7,11,19,24,25,26,27,28,30,31,32,34,35,36,37,39,42,43,44):
            self.assertIn(("query",i),c.requests)
        self.assertGreater(snap["transactions"],0)
        self.assertGreaterEqual(snap["acquisition_seconds"],0)
    def test_monitor_stops_reading_after_transport_failure(self):
        c=Fake();original=c.query
        def fail(i):
            if i==27:
                c.requests.append(("failed",i));raise IOError("transport timeout")
            return original(i)
        c.query=fail
        with self.assertRaisesRegex(IOError,"transport timeout"):
            read_snapshot(c,monitor=True)
        self.assertEqual(c.requests[-1],("failed",27))
    def test_monitor_gap_budget_and_leased_motion(self):
        from studio.controller_dashboard import monitor_gap
        self.assertEqual(monitor_gap(115200,.05),.035)
        self.assertAlmostEqual(monitor_gap(115200,.4),.1)
        self.assertEqual(monitor_gap(115200,2),.15)
        self.assertEqual(monitor_gap(9600,.1),.1)
        self.assertEqual(monitor_gap(115200,2,leased=True),.035)
    def test_idle_calibration_progress_cache_never_caches_state_or_gates(self):
        from studio import controller_native as n
        calls=[]
        def exchange(op,args,count):
            calls.append(args[0])
            return {0xed:n.SIGNATURE,0xf1:4,0xf5:400,0xf6:3}[args[0]]
        c=Fake()
        ext=n.read_extension(c,exchange,progress_cache={"cal_state":4,"cal_progress":400})
        self.assertEqual(calls,[0xed,0xf1,0xf6])
        self.assertEqual(ext["cal_progress"],400)
        calls.clear()
        n.read_extension(c,exchange,progress_cache={"cal_state":0,"cal_progress":0})
        self.assertIn(0xf5,calls)
    def test_direction_required_in_full_and_poll_snapshots(self):
        from studio.controller_dashboard import FLAG_FIELDS,LIVE_FIELDS,OPTIONAL_FIELDS
        self.assertFalse(set(FLAG_FIELDS).intersection(OPTIONAL_FIELDS))
        self.assertTrue(set(FLAG_FIELDS).issubset(LIVE_FIELDS))
        for full in (True,False):
            for direction in (0,1):
                c=Fake();query=c.query
                c.query=lambda i:direction if i==5 else query(i)
                self.assertEqual(read_snapshot(c,full)["data"][5],direction)
            c=Fake();query=c.query
            c.query=lambda i:2 if i==5 else query(i)
            with self.assertRaisesRegex(IOError,"[Dd]ir"):
                read_snapshot(c,full)
            c=Fake();query=c.query
            c.query=lambda i:(_ for _ in ()).throw(IOError("direction timeout")) if i==5 else query(i)
            with self.assertRaisesRegex(IOError,"direction timeout"):
                read_snapshot(c,full)
    def test_direction_change_during_poll_rejected(self):
        c=Fake();query=c.query;directions=iter((0,1))
        c.query=lambda i:next(directions) if i==5 else query(i)
        with self.assertRaisesRegex(IOError,"direction changed"):
            read_snapshot(c)
    def test_poll_cancel_abandons_remaining_fields(self):
        c=Fake();cancel=Event();query=c.query
        def interrupt(i):
            value=query(i);cancel.set();return value
        c.query=interrupt
        with self.assertRaises(SnapshotCancelled):read_snapshot(c,True,cancel)
        self.assertEqual([r for r in c.requests if r[0]=="query"],[("query",0)])
    def test_invalid_enable_and_motion_state(self):
        for field,label in ((6,"Enable mode"),(25,"UART motion state")):
            c=Fake();query=c.query
            c.query=lambda i:255 if i==field else query(i)
            with self.assertRaisesRegex(IOError,label):read_snapshot(c)
    def test_optional_failures_do_not_drop_connection(self):
        c=Fake()
        query=c.query
        def partial(i):
            if i in (21,27,42):raise IOError("unavailable")
            return query(i)
        c.query=partial
        c.encoder_sample=lambda mode:(_ for _ in ()).throw(IOError("encoder timeout"))
        snap=read_snapshot(c,True)
        self.assertIsNone(snap["data"][21])
        self.assertIsNone(snap["data"][27])
        self.assertIsNone(snap["data"][42])
        self.assertIsNone(snap["sample"])
        self.assertEqual(len(snap["warnings"]),4)
        self.assertEqual(snap["data"][24],0)
        c.query=lambda i:(_ for _ in ()).throw(IOError("essential timeout")) if i==24 else query(i)
        with self.assertRaisesRegex(IOError,"essential timeout"):read_snapshot(c)
    def test_wire_snapshot_without_revision_metadata(self):
        from studio.core.factory_studio import FactoryClient
        class Port:
            timeout=.5
            def __init__(self):self.rx=b"";self.writes=[]
            def reset_input_buffer(self):self.rx=b""
            def write(self,frame):
                self.writes.append(frame)
                assert frame[0]==0xe0 and (sum(frame[:-1])&255)==frame[-1]
                if frame[1]==0x8d:
                    selector=frame[2]
                    if selector in (0xfe,0xfd):return len(frame)
                    v={0:1,2:0xe0,7:1,11:25,19:65535,35:1,36:1,37:1,
                       0xed:0x52303232,0xfc:1,0xfb:1}.get(selector,0)
                    body=bytes((0xe0,))+v.to_bytes(4,"big")
                elif frame[1]==0x30:body=bytes((0xe0,))+(65536).to_bytes(6,"big")
                else:raise AssertionError("Unexpected write")
                self.rx=body+bytes((sum(body)&255,))
                return len(frame)
            def flush(self):pass
            def read(self,n):out,self.rx=self.rx[:n],self.rx[n:];return out
        p=Port();c=FactoryClient(p,echo=None)
        snap=read_snapshot(c,True)
        self.assertTrue(snap["verified"])
        self.assertTrue(c.guarded_supported())
        self.assertTrue(c.finite_supported())
        self.assertEqual(snap["sample"][1],65536)
        self.assertIsNone(c.abi)
        self.assertTrue(all(frame[1] in (0x8d,0x30) for frame in p.writes))
        p.writes.clear()
        snap=read_snapshot(c)
        self.assertEqual(snap["sample"][1],65536)
        for selector in (34,35,36,37):
            self.assertEqual(sum(frame[1:3]==bytes((0x8d,selector)) for frame in p.writes),1)
        self.assertEqual(sum(frame[1]==0x30 for frame in p.writes),1)
    def test_grouped_wire_monitor_reduces_traffic_and_retains_guard(self):
        from unittest.mock import patch
        from studio.core import factory_studio as transport
        from studio.controller_dashboard import MONITOR_GROUPS
        from studio.controller_native import MONITOR_SIGNATURE,SIGNATURE

        class Clock:
            now=0.
            def monotonic(self):return self.now
            def sleep(self,seconds):self.now+=seconds

        class Port:
            timeout=.5
            baudrate=115200
            def __init__(self,clock):
                self.clock=clock;self.rx=b"";self.frames=[];self.last_reply=None
                self.corrupt=None;self.overflow=False
            def reset_input_buffer(self):self.rx=b""
            def scalar(self,i):
                return {0:2,2:0xe0,3:16,6:2,7:1,11:25,19:65535,24:1,31:1,
                        35:1,36:1,37:1,42:0x12345678 if self.overflow else 2048,43:2051,
                        0xfe:0x4f533432,0xfd:0x00010004,0xed:SIGNATURE,
                        0xcf:MONITOR_SIGNATURE,0xfb:1,0xf6:3,0xe4:0x5a455233,
                        0xe5:123,0xe3:0x10001}.get(i,0)
            def write(self,frame):
                if self.last_reply is not None:
                    assert self.clock.now-self.last_reply>=.003-1e-9
                assert frame[0]==0xe0 and sum(frame[:-1])&255==frame[-1]
                self.frames.append(frame)
                self.clock.now+=len(frame)*10/self.baudrate
                if frame[1]==0x30:
                    value=65536;width=6
                else:
                    assert frame[1]==0x8d
                    i=frame[2];width=4
                    if 0xd0<=i<=0xd7:
                        fields=MONITOR_GROUPS[i-0xd0];bits=8 if i<0xd5 else 16
                        values=[self.scalar(f) for f in fields]
                        value=sum(v<<(bits*j) for j,v in enumerate(values)) if max(values)<1<<bits else 0xffffffff
                    else:value=self.scalar(i)
                body=bytes((0xe0,))+value.to_bytes(width,"big")
                self.rx=body+bytes(((sum(body)+int(frame[1]==0x8d and frame[2]==self.corrupt))&255,))
                return len(frame)
            def read(self,n):
                out,self.rx=self.rx[:n],self.rx[n:]
                self.clock.now+=.001+len(out)*10/self.baudrate
                self.last_reply=self.clock.now
                return out

        clock=Clock();port=Port(clock)
        with patch.object(transport,"time",clock):
            c=transport.FactoryClient(port,echo=False)
            full=read_snapshot(c,True)
            self.assertTrue(c.packed_monitor)
            port.frames.clear();start=clock.now
            c.packed_monitor=False
            scalar=read_snapshot(c,monitor=True,settings_cache=full["data"],progress_cache=full["extension"])
            scalar_count=len(port.frames);scalar_time=clock.now-start
            self.assertEqual(scalar["transactions"],scalar_count)
            port.frames.clear();start=clock.now;c.packed_monitor=True
            fast=read_snapshot(c,monitor=True,settings_cache=full["data"],progress_cache=full["extension"])
            self.assertEqual(fast["transactions"],len(port.frames))
            self.assertEqual(fast["data"],scalar["data"])
            self.assertEqual(fast["sample"][1],scalar["sample"][1])
            self.assertEqual(fast["display_origin"],scalar["display_origin"])
            self.assertLessEqual(len(port.frames),scalar_count*.7)
            self.assertLessEqual(clock.now-start,scalar_time*.7)
            port.overflow=True
            self.assertEqual(read_snapshot(c,monitor=True)["data"][42],0x12345678)
            port.corrupt=0xd2;port.frames.clear()
            with self.assertRaisesRegex(IOError,"checksum"):
                read_snapshot(c,monitor=True)
            self.assertEqual(port.frames[-1][1:3],bytes((0x8d,0xd2)))
            self.assertTrue(all(f[1] in (0x8d,0x30) for f in port.frames))

    def test_windows_timer_balanced_on_close(self):
        from studio import controller_dashboard as d
        from unittest.mock import patch,Mock
        from types import SimpleNamespace
        import ctypes
        winmm=Mock();winmm.timeBeginPeriod.return_value=0
        with patch.object(d.sys,"platform","win32"),patch.object(ctypes,"WinDLL",return_value=winmm,create=True):
            release=d.request_serial_timer()
            c=SimpleNamespace(port=Mock(),serial_timer_release=release)
            d.close_controller(c)
            winmm.timeBeginPeriod.assert_called_once_with(1)
            winmm.timeEndPeriod.assert_called_once_with(1)
            c.port.close.assert_called_once_with()
            self.assertIsNone(c.serial_timer_release)
            winmm.timeBeginPeriod.return_value=1
            self.assertIsNone(d.request_serial_timer())
    def test_isolated_stall_recovery_requires_confirmed_shutdown(self):
        from studio.controller_dashboard import stall_recovery_ready
        good={"verified":True,"warnings":[],"owner":1,"inhibit":1,"storage":False,"calibration":False,
              "extension":{"gates":0,"cal_state":4},"data":{0:2,7:1,24:0,25:0,26:1,31:0,34:0,35:1,36:1,37:1,39:0}}
        self.assertTrue(stall_recovery_ready(good))
        for change in ({"verified":False},{"warnings":["timeout"]},{"owner":0},{"inhibit":0},{"storage":True},{"calibration":True},{"extension":{"gates":3,"cal_state":4}},{"extension":{"gates":0,"cal_state":5}}):
            self.assertFalse(stall_recovery_ready(dict(good,**change)))
        for field,value in ((24,1),(25,1),(26,0),(31,1),(34,4),(35,0),(39,1),(7,0)):
            self.assertFalse(stall_recovery_ready(dict(good,data={**good["data"],field:value})))
    def test_cached_raw_encoder_selector(self):
        from test_studio_controller_extensions import Client
        c=Client();old=c.exchange;encoded=[0x10001]
        c.exchange=lambda op,args,n:encoded[0] if op==0x8d and args==[0xe3] else old(op,args,n)
        self.assertEqual(read_snapshot(c,True)["raw_encoder"],0)
        encoded[0]=0x14000
        self.assertEqual(read_snapshot(c)["raw_encoder"],16383)
        encoded[0]=0x10000
        self.assertIsNone(read_snapshot(c)["raw_encoder"])
        self.assertFalse(c.writes)
    def test_display_origin_discovery_and_unavailable_state(self):
        from test_studio_controller_extensions import Client
        c=Client();exchange=c.exchange
        state=[0x5a455231];origin=[0xfffffff0]
        def read(op,args,n):
            if op==0x8d and args==[0xe4]:return state[0]
            if op==0x8d and args==[0xe5]:return origin[0]
            return exchange(op,args,n)
        c.exchange=read
        snap=read_snapshot(c,True)
        self.assertTrue(snap["display_origin_capable"])
        self.assertEqual(snap["display_origin"],origin[0])
        state[0]=0x5a455230
        snap=read_snapshot(c)
        self.assertTrue(snap["display_origin_capable"])
        self.assertIsNone(snap["display_origin"])
        state[0]=0x5a455233
        snap=read_snapshot(c)
        self.assertTrue(snap["direction_capable"])
        self.assertEqual(snap["display_origin"],origin[0])
        state[0]=0x5a455232
        snap=read_snapshot(c)
        self.assertTrue(snap["direction_capable"])
        self.assertIsNone(snap["display_origin"])
        state[0]=0xffffffff
        snap=read_snapshot(c)
        self.assertTrue(snap["display_origin_capable"])
        self.assertIsNone(snap["display_origin"])
        self.assertTrue(any("Display reference" in w for w in snap["warnings"]))
        self.assertFalse(c.writes)
        legacy=read_snapshot(Client(),True)
        self.assertFalse(legacy["display_origin_capable"])
        self.assertIsNone(legacy["display_origin"])
    def test_recognized_extension_loss_is_read_only(self):
        from test_studio_controller_extensions import Client
        c=Client()
        self.assertTrue(read_snapshot(c)["verified"])
        original=c.exchange
        for failure in ("timeout","invalid signature"):
            def changed(op,args,n):
                if op==0x8d and args==[0xed]:
                    if failure=="timeout":raise IOError("extension timeout")
                    return 0xffffffff
                return original(op,args,n)
            c.exchange=changed
            snap=read_snapshot(c)
            self.assertFalse(snap["verified"])
            self.assertIsNone(snap["extension"])
            self.assertIn("Native extension status unavailable",snap["warnings"])
            self.assertFalse(c.writes)
        c.exchange=original
        self.assertTrue(read_snapshot(c)["verified"])
    def test_shutdown_requires_native_gate_and_idle_confirmation(self):
        from test_studio_controller_extensions import Client
        c=Client()
        c.rework=True
        good={"extension":{"gates":0},"inhibit":1,"data":{24:0,25:0}}
        self.assertIs(confirm_shutdown(c,good),good)
        for changes,label in (
            ({"extension":None},"readback unavailable"),
            ({"extension":{"gates":3}},"gate shutdown not confirmed"),
            ({"extension":{}}, "gate shutdown not confirmed"),
            ({"cal_busy":True},"Calibration cancellation"),
            ({"inhibit":None},"motion stop not confirmed"),
            ({"data":{24:1,25:0}},"motion stop not confirmed"),
            ({"data":{24:0,25:2}},"motion stop not confirmed"),
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(IOError,label):
                    confirm_shutdown(c,dict(good,**changes))
        # The legacy ABI has no native gate extension. Its confirmed logical
        # output and idle readbacks remain sufficient for that interface.
        legacy=dict(good,extension=None)
        self.assertIs(confirm_shutdown(Fake(),legacy),legacy)
    def test_bad_readback(self):
        c=Fake();c.bad=True
        self.assertFalse(read_snapshot(c)["verified"])
        c.bad=False;c.abi=0x10003
        self.assertTrue(read_snapshot(c)["verified"])
        c.abi=0x12345678
        self.assertFalse(read_snapshot(c)["verified"])
        c.exchange=lambda op,args,n:0x52303232 if args==[0xed] else 0
        self.assertTrue(read_snapshot(c)["verified"])
    def test_package_build_info(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"manifest.json"
            self.assertEqual(package_build_info(path),"not available")
            path.write_text('{"integration_commit":"bad"}',encoding="utf-8")
            self.assertEqual(package_build_info(path),"not available")
            path.write_text('{"integration_commit":"'+'a'*40+'"}',encoding="utf-8")
            self.assertEqual(package_build_info(path),'a'*40)
            path.write_text('{"local_build":true,"application_sha256":"'+'b'*64+'"}',encoding="utf-8")
            self.assertEqual(package_build_info(path),"local candidate SHA-256 "+'b'*64)
            path.write_text('broken',encoding="utf-8")
            self.assertEqual(package_build_info(path),"not available")
    def test_signed(self):
        self.assertEqual(signed32(0xffffffff),-1)

if __name__=="__main__":unittest.main()
