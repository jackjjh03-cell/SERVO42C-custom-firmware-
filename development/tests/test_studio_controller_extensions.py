import unittest
from threading import Event
from unittest.mock import patch
from studio import controller_native as n
from studio.controller_dashboard import read_snapshot, disconnect_hold_ready

class Client:
    abi=0x00010004
    def __init__(self):
        self.mode=2;self.state=0;self.gates=3;self.inhibited=False;self.motion=0;self.lease=0;self.writes=[]
    def identify(self):return self.mode
    def pc_inhibited(self):return self.inhibited
    def calibration_fault(self):return False
    def disabled(self):
        if not self.inhibited or self.gates:raise ValueError('not disabled')
    def query(self,i):return {0:self.mode,3:16,4:1200,7:1,11:25,13:1200,19:65535,24:int(bool(self.gates)),25:self.motion,31:int(not self.inhibited),35:1,36:1,37:1}.get(i,0)
    def report(self):return [self.query(i) for i in range(45)]
    def encoder_sample(self,mode):return (1.,65536) if mode else None
    def exchange(self,op,args,count):
        if op==0x8d and 0<=args[0]<45:return self.query(args[0])
        if op==0x8d:return {0xed:n.SIGNATURE,0xf1:self.state,0xf5:10,0xf6:self.gates,0xfc:int(self.inhibited),0xfb:1,0xf2:0,0xf0:self.lease}.get(args[0],0)
        if op==0xab:return ((args[0]<<8)|args[1])*81
        self.writes.append((op,args))
        if op==0x8e and args==[5]:self.state=1
        if op==0xa0:self.lease=(args[0]<<8)|args[1]
        if op==0xf6 and args==[0]:
            if not self.motion or not self.lease or self.inhibited:return 0
            self.motion=0;self.lease=0
        elif op==0xf7:
            self.motion=0;self.lease=0
        elif op in (0xf6,0xaa):self.motion=1
        return 1

class RestoreClient(Client):
    def __init__(self):
        super().__init__();self.inhibited=True;self.gates=0;self.staged=[];self.committed=[]
        self.bad_read=False;self.cancel_at=None;self.cancel=None
    def stop_disable(self):
        self.writes.append((0x8e,[0]));self.state=0;self.staged=[]
    def exchange(self,op,args,count):
        if op==0x8d and args==[0xe6]:return n.CALIBRATION_RESTORE_SIGNATURE
        if op==0x8e and args in ([7],[8]):
            self.writes.append((op,args));self.state=6;self.staged=[];return 1
        if op==0xac:
            self.writes.append((op,args));self.staged.append((args[0]<<8)|args[1])
            if len(self.staged)==self.cancel_at:self.cancel.set()
            return len(self.staged)
        if op==0xab and args[0]==0x80:
            return self.staged[args[1]]+int(self.bad_read)
        if op==0x8e and args==[9]:
            self.writes.append((op,args));self.committed=list(self.staged);self.state=4;return 1
        if op==0xab and self.state==4:return self.committed[(args[0]<<8)|args[1]]
        return super().exchange(op,args,count)

class PackedClient(Client):
    def __init__(self):
        super().__init__();self.groups=[];self.scalar_requests=[];self.bad_group=None;self.oversize_adc=False
    def query(self,i):
        self.scalar_requests.append(i)
        if i==42 and self.oversize_adc:return 0x12345678
        return super().query(i)
    def exchange(self,op,args,count):
        from studio.controller_dashboard import MONITOR_GROUPS
        if op==0x8d and args==[0xcf]:return n.MONITOR_SIGNATURE
        if op==0x8d and 0xd0<=args[0]<=0xd7:
            self.groups.append(args[0])
            if self.bad_group==args[0]:raise IOError("group timeout")
            group=args[0]-0xd0;width=8 if group<5 else 16
            fields=MONITOR_GROUPS[group]
            values=[self.query(i) if i<45 else super(PackedClient,self).exchange(0x8d,[i],4) for i in fields]
            if any(v>=1<<width for v in values):return 0xffffffff
            return sum(v<<(i*width) for i,v in enumerate(values))
        return super().exchange(op,args,count)

class ExtensionTests(unittest.TestCase):
    def test_packed_monitor_matches_scalar_with_fewer_transactions(self):
        c=PackedClient();full=read_snapshot(c,True)
        self.assertTrue(c.packed_monitor)
        scalar=read_snapshot(c)
        c.groups.clear()
        fast=read_snapshot(c,monitor=True,progress_cache=scalar["extension"])
        self.assertTrue(fast["packed_monitor"])
        self.assertEqual(fast["data"],scalar["data"])
        self.assertEqual(fast["sample"],scalar["sample"])
        for field in ("verified","owner","inhibit","storage","calibration"):
            self.assertEqual(fast[field],scalar[field])
        self.assertLessEqual(fast["transactions"],scalar["transactions"]-14)
        # Start/end checks must not be satisfied from the acquisition-local cache.
        for group in (0xd0,0xd1,0xd4):self.assertEqual(c.groups.count(group),2)
        self.assertEqual(c.groups.count(0xd2),1)
        self.assertEqual(c.writes,[])
    def test_packed_monitor_scalar_overflow_and_transport_failure(self):
        c=PackedClient();read_snapshot(c,True)
        c.oversize_adc=True
        fast=read_snapshot(c,monitor=True)
        self.assertEqual(fast["data"][42],0x12345678)
        c.bad_group=0xd2
        with self.assertRaisesRegex(IOError,"group timeout"):read_snapshot(c,monitor=True)
        self.assertEqual(c.groups[-1],0xd2)
        self.assertEqual(c.writes,[])
    def test_packed_monitor_detects_direction_change_at_end(self):
        c=PackedClient();read_snapshot(c,True)
        original=c.exchange;reads=0
        def exchange(op,args,nbytes):
            nonlocal reads
            value=original(op,args,nbytes)
            if op==0x8d and args==[0xd0]:
                reads+=1
                if reads==2:value^=1<<8
            return value
        c.exchange=exchange
        with self.assertRaisesRegex(IOError,"direction changed"):
            read_snapshot(c,monitor=True)

    def test_packed_monitor_uses_final_motion_and_stall_fields(self):
        c=PackedClient();read_snapshot(c,True)
        original=c.exchange;reads=0
        def exchange(op,args,count):
            nonlocal reads
            if op==0x8d and args==[0xd1]:
                reads+=1
                if reads==2:c.motion=0
            value=original(op,args,count)
            if op==0x8d and args==[0xd1] and reads==2:
                value|=1<<16
            return value
        c.motion=2;c.exchange=exchange
        snap=read_snapshot(c,monitor=True)
        self.assertEqual(snap["data"][25],0)
        self.assertEqual(snap["data"][26],1)
        self.assertEqual(reads,2)
        self.assertEqual(c.writes,[])
    def test_packed_monitor_rejects_late_enable_protection_change(self):
        for shift in (16,24):
            c=PackedClient();read_snapshot(c,True)
            original=c.exchange;reads=0
            def exchange(op,args,count):
                nonlocal reads
                value=original(op,args,count)
                if op==0x8d and args==[0xd0]:
                    reads+=1
                    if reads==2:value^=1<<shift
                return value
            c.exchange=exchange
            with self.assertRaisesRegex(IOError,"enable/protection changed"):
                read_snapshot(c,monitor=True)
            self.assertEqual(c.writes,[])
    def test_packed_monitor_final_check_follows_encoder_reference(self):
        c=PackedClient();read_snapshot(c,True)
        c.display_origin_capable=True;c.raw_encoder_capable=True
        original=c.exchange;calls=[]
        def exchange(op,args,count):
            if op==0x8d:calls.append(args[0])
            if op==0x8d and args==[0xe4]:return 0x5a455233
            if op==0x8d and args==[0xe5]:return 0
            if op==0x8d and args==[0xe3]:return 0x10001
            return original(op,args,count)
        c.exchange=exchange
        read_snapshot(c,monitor=True)
        self.assertGreater(len(calls)-1-calls[::-1].index(0xd1),calls.index(0xe3))
        self.assertEqual(calls.count(0xd1),2)
        self.assertEqual(c.writes,[])

    def test_restore_stages_reads_and_commits_once(self):
        from studio.calibration_archive import document
        knots=[i*16384//200 for i in range(200)]
        c=RestoreClient();self.assertEqual(n.restore_knots(c,document(knots,25,"A"),Event()),knots)
        self.assertEqual(c.writes.count((0x8e,[9])),1)
        self.assertEqual(len([x for x in c.writes if x[0]==0xac]),200)
        self.assertTrue(c.inhibited);self.assertEqual(c.gates,0)
    def test_restore_verifies_commit_after_lost_acknowledgement(self):
        from studio.calibration_archive import document
        knots=[i*16384//200 for i in range(200)]
        c=RestoreClient();original=c.exchange
        states=iter((7,8,4))
        def exchange(op,args,count):
            if op==0x8e and args==[9]:
                original(op,args,count)
                c.state=7
                raise IOError("response timeout")
            if op==0x8d and args==[0xf1] and c.state in (7,8):
                c.state=next(states)
            return original(op,args,count)
        c.exchange=exchange
        with patch("time.sleep"):
            self.assertEqual(n.restore_knots(c,document(knots,25,"A"),Event()),knots)
        self.assertEqual(c.writes.count((0x8e,[9])),1)
        self.assertNotIn((0x8e,[0]),c.writes)
        self.assertTrue(c.inhibited);self.assertEqual(c.gates,0)
    def test_restore_unconfirmed_commit_leaves_staging_for_explicit_abort(self):
        from studio.calibration_archive import document
        knots=[i*16384//200 for i in range(200)]
        c=RestoreClient();original=c.exchange
        def exchange(op,args,count):
            if op==0x8e and args==[9]:
                c.writes.append((op,args))
                raise IOError("response timeout")
            return original(op,args,count)
        c.exchange=exchange
        with self.assertRaisesRegex(ValueError,"Use Disable to abort"):
            n.restore_knots(c,document(knots,25,"A"),Event())
        self.assertEqual(c.writes.count((0x8e,[9])),1)
        self.assertNotIn((0x8e,[0]),c.writes)
        self.assertEqual(c.staged,knots)
    def test_restore_explicit_commit_rejection_aborts_staging_once(self):
        from studio.calibration_archive import document
        knots=[i*16384//200 for i in range(200)]
        c=RestoreClient();original=c.exchange
        def exchange(op,args,count):
            if op==0x8e and args==[9]:
                c.writes.append((op,args))
                return 0
            return original(op,args,count)
        c.exchange=exchange
        with self.assertRaisesRegex(ValueError,"rejected calibration commit"):
            n.restore_knots(c,document(knots,25,"A"),Event())
        self.assertEqual(c.writes[-2:],[(0x8e,[9]),(0x8e,[0])])
        self.assertEqual(c.staged,[])
    def test_restore_cancellation_or_mismatch_never_commits(self):
        from studio.calibration_archive import document
        doc=document([i*16384//200 for i in range(200)],25,"A")
        c=RestoreClient();c.bad_read=True
        with self.assertRaisesRegex(IOError,"Staged readback mismatch"):n.restore_knots(c,doc,Event())
        self.assertNotIn((0x8e,[9]),c.writes);self.assertEqual(c.writes[-1],(0x8e,[0]))
        c=RestoreClient();c.cancel=Event();c.cancel_at=5
        with self.assertRaises(n.MotionCancelled):n.restore_knots(c,doc,c.cancel)
        self.assertNotIn((0x8e,[9]),c.writes);self.assertEqual(c.writes[-1],(0x8e,[0]))
    def test_restore_geometry_and_capability_checked_before_writes(self):
        from studio.calibration_archive import document
        doc=document([i*16384//200 for i in range(200)],50,"A")
        c=RestoreClient()
        with self.assertRaisesRegex(ValueError,"geometry"):n.restore_knots(c,doc,Event())
        self.assertEqual(c.writes,[])
        c=Client();c.inhibited=True;c.gates=0
        with self.assertRaisesRegex(ValueError,"does not support"):n.restore_knots(c,doc,Event())
        self.assertEqual(c.writes,[])

    def test_shared_zero_waits_for_confirmed_controller_origin(self):
        class ZeroClient(Client):
            def __init__(self):
                super().__init__();self.status=iter((0x5a455232,0x5a455233,0x5a455233))
            def exchange(self,op,args,count):
                if op==0x8d and args==[0xe4]:return next(self.status)
                if op==0x8d and args==[0xe5]:return 123456
                return super().exchange(op,args,count)
        c=ZeroClient()
        self.assertEqual(n.set_shared_zero(c,Event()),123456)
        self.assertEqual(c.writes,[(0x8e,[6])])
    def test_shared_zero_rejection_and_cancel_never_retry(self):
        c=Client();c.exchange=lambda *args:0
        with self.assertRaisesRegex(IOError,"rejected"):n.set_shared_zero(c,Event())
        cancel=Event();cancel.set()
        with self.assertRaises(n.MotionCancelled):n.set_shared_zero(c,cancel)
    def test_disconnect_hold_requires_stationary_verified_en_hold(self):
        c=Client()
        original=c.query
        c.query=lambda i:2 if i==6 else original(i)
        result=read_snapshot(c)
        self.assertTrue(disconnect_hold_ready(result))
        self.assertEqual(c.writes,[])
        for field,value in ((0,1),(6,0),(6,1),(7,0),(24,0),(25,1),(25,2),(26,1),(31,0),(34,1),(35,0),(36,0),(37,0),(39,1)):
            changed=dict(result,data=dict(result["data"]))
            changed["data"][field]=value
            self.assertFalse(disconnect_hold_ready(changed),(field,value))
        for field,value in (("verified",False),("owner",0),("inhibit",1),("storage",1),("calibration",1),("warnings",["timeout"]),("cal_busy",True)):
            self.assertFalse(disconnect_hold_ready(dict(result,**{field:value})),field)
        for gates in (0,1,2):
            self.assertFalse(disconnect_hold_ready(dict(result,extension=dict(result["extension"],gates=gates))))

    def test_cancel_extension_poll_at_serial_boundary(self):
        from studio.controller_dashboard import SnapshotCancelled
        for cancel_after in (1,2,3,4):
            c=Client();cancel=Event();calls=[];original=c.exchange
            def exchange(op,args,n):
                calls.append((op,args))
                result=original(op,args,n)
                if len(calls)==cancel_after:cancel.set()
                return result
            c.exchange=exchange
            with self.assertRaises(SnapshotCancelled):read_snapshot(c,cancel=cancel)
            self.assertEqual(len(calls),cancel_after)
            self.assertEqual(c.writes,[])
    def test_optional_position_timestamp(self):
        c=Client()
        result=read_snapshot(c)
        self.assertIsNotNone(result["pulse_stamp"])
        self.assertLessEqual(result["pulse_stamp"],result["received"])
        original=c.query
        def fail(i):
            if i==28:raise IOError("pulse timeout")
            return original(i)
        c.query=fail
        result=read_snapshot(c)
        self.assertIsNone(result["pulse_stamp"])
        self.assertIsNone(result["data"][28])
    def test_current_reference(self):
        c=Client()
        self.assertIsNone(n.read_current_reference(c))
        class Electrical(Client):
            def exchange(self,op,args,count):
                if op==0x8d and args[0] in (0xe8,0xe9,0xea,0xeb):
                    return {0xe8:0x43555231,0xe9:2048,0xea:2050,0xeb:1800}[args[0]]
                return super().exchange(op,args,count)
            def query(self,i):
                return {42:1900,43:2200}.get(i,super().query(i))
        c=Electrical()
        value=n.read_current_reference(c)
        self.assertTrue(value["valid"])
        self.assertEqual((value["difference1"],value["difference2"]),(148,-150))
        self.assertIn("148 / -150 counts",n.current_reference_text(value))
        self.assertEqual(c.writes,[])
        c.query=lambda i:65535
        value=n.read_current_reference(c)
        self.assertFalse(value["valid"]);self.assertIsNone(value["difference1"])
        self.assertEqual(c.writes,[])
    def test_calibration(self):
        c=Client();c.inhibited=True;c.gates=0
        n.start_calibration(c,Event());self.assertEqual(c.writes,[(0x8e,[5])]);self.assertTrue(read_snapshot(c)['cal_busy'])
        c.state=4;self.assertEqual(len(n.read_knots(c,Event())),200);self.assertFalse(read_snapshot(c).get('cal_busy'))
    def test_read_calibration_during_idle_uart_hold_is_read_only(self):
        c=Client();c.state=4
        records=n.read_knots(c,Event())
        self.assertEqual(len(records),200)
        self.assertEqual(c.gates,3)
        self.assertEqual(c.writes,[])
        c.motion=1
        with self.assertRaisesRegex(ValueError,"Stop commanded movement"):
            n.read_knots(c,Event())
        c.motion=0;c.mode=1
        with self.assertRaisesRegex(ValueError,"Disable output"):
            n.read_knots(c,Event())
    def test_rejected_record_reports_index(self):
        c=Client();c.state=4
        exchange=c.exchange
        c.exchange=lambda op,args,count:0xffffffff if op==0xab and args==[0,16] else exchange(op,args,count)
        with self.assertRaisesRegex(ValueError,"17/200"):
            n.read_knots(c,Event())
        self.assertEqual(c.writes,[])
    def test_reject_failed_or_interrupted_calibration_table(self):
        c=Client();c.inhibited=True;c.gates=0
        c.state=5
        with self.assertRaises(ValueError):n.read_knots(c,Event())
        c.state=4;c.calibration_fault=lambda:True
        with self.assertRaises(ValueError):n.read_knots(c,Event())
        class Interrupted(Client):
            def exchange(self,op,args,count):
                if op==0xab and args==[0,199]:self.state=5
                return super().exchange(op,args,count)
        c=Interrupted();c.inhibited=True;c.gates=0;c.state=4
        with self.assertRaisesRegex(ValueError,"changed or became invalid"):n.read_knots(c,Event())
        self.assertEqual(c.writes,[])
    def test_calibration_snapshot_transition(self):
        class Queued(Client):
            def query(self,i):
                self.state=1
                return super().query(i)
        c=Queued();c.inhibited=True;c.gates=0
        result=read_snapshot(c)
        self.assertTrue(result["cal_busy"])
        self.assertNotIn("data",result)
    def test_snapshot_reports_exact_invalid_field(self):
        c=Client()
        c.query=lambda i:255 if i==35 else Client.query(c,i)
        with self.assertRaisesRegex(IOError,"LUT ready=255"):
            read_snapshot(c)
    def test_initial_partial_extension_read_is_not_legacy_fallback(self):
        for selector in (0xf1,0xf5,0xf6):
            with self.subTest(selector=selector):
                c=Client();exchange=c.exchange
                def partial(op,args,count):
                    if op==0x8d and args==[selector]:
                        raise IOError("first status timeout")
                    return exchange(op,args,count)
                c.exchange=partial
                snap=read_snapshot(c)
                self.assertTrue(c.rework)
                self.assertFalse(snap["verified"])
                self.assertIsNone(snap["extension"])
                self.assertEqual(c.writes,[])
                c.exchange=exchange
                self.assertTrue(read_snapshot(c)["verified"])
    def test_identify_retains_discovered_extension_on_timeout(self):
        from studio.core.factory_studio import FactoryClient
        c=Client();c.address=0xe0
        query=c.query;c.query=lambda i:c.address if i==2 else query(i)
        self.assertEqual(FactoryClient.identify(c),2)
        self.assertTrue(c.rework)
        exchange=c.exchange
        def timeout(op,args,count):
            if op==0x8d and args==[0xed]:raise IOError("signature timeout")
            return exchange(op,args,count)
        c.exchange=timeout
        self.assertEqual(FactoryClient.identify(c),2)
        self.assertTrue(c.rework)
        self.assertFalse(read_snapshot(c)["verified"])
        self.assertEqual(c.writes,[])
    def test_finite_motion_checks_native_faults_and_gates_before_dispatch(self):
        from studio.core.factory_studio import FactoryClient
        class Finite(Client):
            start_increment=FactoryClient.start_increment
            def __init__(self):
                super().__init__();self.rework=True;self.override={};self.after_profile={}
            def finite_supported(self):return True
            def profiles_supported(self):return True
            def configure_profile(self,*args,**kwargs):
                self.override.update(self.after_profile)
            def exchange(self,op,args,count):
                if op==0x3a:return 1
                if op==0x8d and args[0] in self.override:return self.override[args[0]]
                return super().exchange(op,args,count)
        for selector,value in ((0xed,0xffffffff),(0xf2,1),(0xf3,1),(0xf6,1),(0xf1,1),(0xf1,5)):
            for after in (False,True):
                with self.subTest(selector=selector,value=value,after_profile=after):
                    c=Finite()
                    (c.after_profile if after else c.override)[selector]=value
                    with self.assertRaises(ValueError):
                        c.start_increment(45,3,(1,2),Event())
                    self.assertEqual(c.writes,[])
        c=Finite()
        self.assertEqual(c.start_increment(45,3,(1,2),Event()),400)
        self.assertEqual(c.writes,[(0xfd,[131,0,0,1,144])])
    def test_finite_move_cancellation_before_dispatch_is_distinct(self):
        from studio.core.factory_studio import FactoryClient
        class Finite(Client):
            start_increment=FactoryClient.start_increment
            configure_profile=FactoryClient.configure_profile
            def finite_supported(self):return True
            def profiles_supported(self):return True
            def exchange(self,op,args,count):
                if op==0x3a:return 1
                return super().exchange(op,args,count)

        for cancel_at_profile in (False,True):
            with self.subTest(cancel_at_profile=cancel_at_profile):
                c=Finite();cancel=Event()
                if cancel_at_profile:
                    def read_profile():
                        cancel.set()
                        return 0,0
                    c.profile_config=read_profile
                else:cancel.set()
                with self.assertRaises(n.MotionCancelled):
                    c.start_increment(45,3,(1,2),cancel)
                self.assertEqual(c.writes,[])
    def test_motion_and_cancel(self):
        c=Client();cancel=Event();n.leased_motion(c,2,100,-1,False,cancel)
        self.assertEqual(c.writes,[(0xa0,[0,100]),(0xf6,[2])]);n.renew(c,2,-1,cancel)
        c.lease=0
        with self.assertRaises(IOError):n.renew(c,2,-1,cancel)
        c.motion=0;cancel.set()
        with self.assertRaises(ValueError):n.leased_motion(c,2,100,1,False,cancel)
        self.assertEqual(len(c.writes),3)
    def test_normal_release_keeps_drive_and_revokes_motion(self):
        c=Client();cancel=Event()
        n.leased_motion(c,2,100,1,False,cancel)
        n.stop_hold(c)
        self.assertEqual(c.writes[-1],(0xf6,[0]))
        self.assertEqual((c.motion,c.lease,c.gates,c.inhibited),(0,0,3,False))
        n.leased_motion(c,2,100,-1,False,cancel)
        n.stop_hold(c)
        self.assertEqual((c.motion,c.lease,c.gates,c.inhibited),(0,0,3,False))
    def test_release_after_cancelled_start_clears_idle_authorization(self):
        c=Client();c.lease=100
        n.stop_hold(c)
        self.assertEqual(c.writes,[(0xf6,[0]),(0xf7,[])])
        self.assertEqual((c.motion,c.lease,c.gates,c.inhibited),(0,0,3,False))
    def test_active_stop_rejection_requires_shutdown_not_retry(self):
        class Legacy(Client):
            def exchange(self,op,args,count):
                if op==0xf6 and args==[0]:
                    self.writes.append((op,args));return 0
                return super().exchange(op,args,count)
        c=Legacy();n.leased_motion(c,2,100,1,False,Event())
        with self.assertRaises(ValueError):n.stop_hold(c)
        self.assertEqual(c.writes[-1],(0xf6,[0]))
        self.assertNotIn((0xf7,[]),c.writes)
    def test_cancel_during_readiness_no_motion_or_lease(self):
        for cut in (1,4,8):
            c=Client();cancel=Event();reads=[];query=c.query
            def interrupt(i):
                reads.append(i)
                if len(reads)==cut:cancel.set()
                return query(i)
            c.query=interrupt
            with self.assertRaisesRegex(ValueError,"cancelled"):
                n.leased_motion(c,5,100,1,False,cancel)
            self.assertEqual(len(reads),cut)
            self.assertEqual(c.writes,[])
    def test_rejected_renewal_is_not_retried(self):
        class ExpiringClient(Client):
            def exchange(self,op,args,count):
                if op==0xf6 and self.motion==1:
                    self.lease=0;self.motion=0;self.inhibited=True
                    self.writes.append((op,args))
                    return 0
                return super().exchange(op,args,count)
        c=ExpiringClient();cancel=Event()
        n.leased_motion(c,2,100,1,False,cancel)
        with self.assertRaises(IOError):n.renew(c,2,1,cancel)
        self.assertEqual(c.writes,[(0xa0,[0,100]),(0xf6,[130]),(0xf6,[130])])
        with self.assertRaises(IOError):n.renew(c,2,1,cancel)
        self.assertEqual(len(c.writes),3)

    def test_native_diagnostic_console(self):
        c=Client()
        self.assertEqual(n.diagnostic_read(c,"8D 07"),"8D 07 -> 0x00000001 (1)")
        for command in ("F6 81","8E 04","8D FF","8D 100","8D -1","8D xx","8D","8D 01 02"):
            with self.assertRaises(ValueError):n.diagnostic_read(c,command)
        self.assertEqual(c.writes,[])

    def test_torque(self):
        c=Client();n.leased_motion(c,100,100,-1,True,Event());self.assertEqual(c.writes[-1],(0xaa,[255,156]))
        c.motion=0
        with self.assertRaises(ValueError):n.leased_motion(c,1001,100,1,True,Event())
