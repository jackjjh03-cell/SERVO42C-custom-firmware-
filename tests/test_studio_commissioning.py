import unittest
from unittest.mock import patch
from studio import commissioning as c, protocol as p
from studio.client import DeviceRejected

class Controller:
    def __init__(self,flags=130,faults=8):
        self.flags=flags;self.faults=faults;self.writes=[];self.physical=True;self.generation=0
    def status(self):
        return dict(state=3 if self.faults else 0,faults=self.faults,observed=self.faults)
    def run_status(self):return dict(flags=self.flags,pending_fault=0)
    def write(self,op,*args):
        self.writes.append((op,args))
        if op==p.SET_ENABLE_HOLD:
            self.flags=(self.flags&~66)|(64 if args[0] else 2 if self.physical else 0)
        elif op==p.SAVE_SETTINGS:
            assert not self.flags&3
            self.generation+=1
    def read(self,op):
        if op==p.GET_STORAGE:return (bool(self.generation),0,self.generation)
        if op==p.GET_DRIVE:return (16,1000,500,2048,300,25,0,600,0)
        if op==p.LUT_STATUS:return (0,0,p.LUT_LEGACY)
        if op==p.CAL_READINESS:return (8 if self.flags&64 else 0,500)
        raise AssertionError(op)

class ConfigurationController(Controller):
    def __init__(self,**kwargs):
        super().__init__(**kwargs)
        self.mode=0
        self.groups={p.GET_CONFIG:(4096,2048,100,800,100,100,2),p.GET_PID:(4096,0,0,2,500),
                     p.GET_MOTION:(10000,30000,15000,60000,1),p.GET_DRIVE:(16,1000,500,286,300,25,0,600,0),
                     p.GET_LIMITS:(-65536,65536,0)}
        self.reject=None
    def status(self):return dict(super().status(),mode=self.mode)
    def read(self,op):
        return self.groups[op] if op in self.groups else super().read(op)
    def write(self,op,*args):
        if op==self.reject:raise ValueError("rejected by test controller")
        super().write(op,*args)
        mapping={p.SET_CONFIG:p.GET_CONFIG,p.SET_PID:p.GET_PID,p.SET_MOTION:p.GET_MOTION,p.SET_DRIVE:p.GET_DRIVE,p.SET_LIMITS:p.GET_LIMITS}
        if op in mapping:self.groups[mapping[op]]=tuple(args)
        if op==p.SELECT_MODE:self.mode=args[0]

@patch('studio.commissioning.time.sleep',lambda _:None)
class CommissioningTests(unittest.TestCase):
    def test_save_with_physical_enable(self):
        d=Controller()
        self.assertEqual(c.save(d),1)
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(1,)),(p.SAVE_SETTINGS,())])
        self.assertTrue(d.flags&64)
    def test_verified_readback(self):
        d=Controller();actual=d.read(p.GET_DRIVE)
        monitor,before,after=c.configure_verified(d,p.SET_DRIVE,p.GET_DRIVE,*actual)
        self.assertEqual((before,after),(actual,actual))
        self.assertEqual(monitor[1]['flags']&64,64)
        with self.assertRaises(ValueError):c.configure_verified(d,p.SET_DRIVE,p.GET_DRIVE,*((32,)+actual[1:]))
        self.assertNotIn(p.SAVE_SETTINGS,[op for op,_ in d.writes])
    def test_motor_current_preserves_other_settings(self):
        class Writable(Controller):
            drive=(16,1000,500,286,300,25,0,600,0)
            def read(self,op):
                return self.drive if op==p.GET_DRIVE else super().read(op)
            def write(self,op,*args):
                super().write(op,*args)
                if op==p.SET_DRIVE:self.drive=tuple(args)
        d=Writable();before=d.drive
        monitor,old,actual=c.set_motor_current(d,400)
        self.assertEqual(old,before)
        self.assertEqual(actual,before[:2]+(400,)+before[3:])
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(1,)),(p.SET_DRIVE,actual)])
        d.writes.clear()
        self.assertEqual(c.set_motor_current(d,400)[1:],(actual,actual))
        self.assertEqual(d.writes,[])
        for value in (600,1200,2000,3000):
            d.writes.clear()
            _,_,actual=c.set_motor_current(d,value)
            self.assertEqual(actual[2],value)
            self.assertEqual(actual[7],600)
        with self.assertRaises(ValueError):c.set_motor_current(d,1200,legacy=True)
        for value in (0,3001,65536):
            d.writes.clear()
            with self.assertRaises(ValueError):c.set_motor_current(d,value)
            self.assertEqual(d.writes,[])
        d=Writable(flags=131)
        with self.assertRaises(ValueError):c.set_motor_current(d,400)
        self.assertEqual(d.writes,[])
    def test_configuration_changes_and_save(self):
        from studio import profiles
        d=ConfigurationController();baseline=profiles.read_groups(d)
        self.assertEqual(d.writes,[])
        drive=baseline["Drive"][:2]+(400,)+baseline["Drive"][3:]
        applied,gen,error,monitor=c.apply_configuration(d,{"Drive":drive},baseline,1,True,0)
        self.assertEqual(applied,{"Drive":drive})
        self.assertEqual(gen,1);self.assertIsNone(error)
        self.assertEqual([op for op,_ in d.writes],[p.SET_ENABLE_HOLD,p.SET_DRIVE,p.SELECT_MODE,p.SAVE_SETTINGS])
        self.assertEqual(monitor[0]["mode"],1)
        self.assertNotIn(p.ARM,[op for op,_ in d.writes])
    def test_configuration_partial_failure_no_save(self):
        from studio import profiles
        d=ConfigurationController();baseline=profiles.read_groups(d);d.reject=p.SET_DRIVE
        pid=(8192,0,0,2,500)
        drive=baseline["Drive"][:2]+(400,)+baseline["Drive"][3:]
        applied,gen,error,_=c.apply_configuration(d,{"PID":pid,"Drive":drive},baseline,1,True,0)
        self.assertEqual(applied,{"PID":pid});self.assertIsNone(gen);self.assertIn("Drive failed",error)
        self.assertNotIn(p.SAVE_SETTINGS,[op for op,_ in d.writes]);self.assertNotIn(p.SELECT_MODE,[op for op,_ in d.writes])
    def test_configuration_stale_or_invalid_never_writes(self):
        from studio import profiles
        d=ConfigurationController();baseline=profiles.read_groups(d)
        with self.assertRaises(ValueError):c.apply_configuration(d,{"Drive":(1,)},baseline)
        d.mode=1
        with self.assertRaises(ValueError):c.apply_configuration(d,{},baseline,0,True,0)
        d.mode=0;d.groups[p.GET_PID]=(8192,0,0,2,500)
        with self.assertRaises(ValueError):c.apply_configuration(d,{},baseline,0,True,0)
        self.assertEqual(d.writes,[])
    def test_arm_preflight_rejects_missing_feedback(self):
        d=Controller(flags=192,faults=0)
        with self.assertRaisesRegex(ValueError,"current feedback"):c.arm_motor(d)
        self.assertEqual(d.writes,[])
        d.flags=196
        with self.assertRaisesRegex(ValueError,"calibrated encoder"):c.arm_motor(d)
        self.assertEqual(d.writes,[])
    def test_uncalibrated_open_preflight(self):
        class OpenFixture(ConfigurationController):
            raw=True
            def status(self):
                return dict(super().status(),position_lost=True,state=2 if self.flags&1 else 0)
            def read(self,op):
                if op==p.HELLO:return (0,1,30,0)
                if op==p.GET_BENCH:return (0,)*17+(2 if self.raw else 0,)
                return super().read(op)
            def write(self,op,*args):
                super().write(op,*args)
                if op==p.ARM:self.flags|=1
        for case in ("valid","raw","limits","policy"):
            d=OpenFixture(flags=196,faults=0);d.mode=5;d.generation=1
            d.groups[p.GET_CONFIG]=d.groups[p.GET_CONFIG][:-1]+(0 if case!="policy" else 2,)
            if case=="raw":d.raw=False
            if case=="limits":d.groups[p.GET_LIMITS]=(-100,100,1)
            if case=="valid":
                status,run=c.arm_motor(d);self.assertEqual(status["state"],2)
                self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(0,)),(p.ARM,())])
            else:
                with self.assertRaises(ValueError):c.arm_motor(d)
                self.assertEqual(d.writes,[])
    def test_arm_rejection_restores_hold(self):
        class ArmedFixture(ConfigurationController):
            def status(self):
                return dict(super().status(),position_lost=False)
            def write(self,op,*args):
                if op==p.ARM:raise DeviceRejected(op,2)
                super().write(op,*args)
        d=ArmedFixture(flags=204,faults=0);d.generation=1
        with self.assertRaisesRegex(ValueError,"ARM rejected"):c.arm_motor(d)
        self.assertTrue(d.flags&64)
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(0,)),(p.SET_ENABLE_HOLD,(1,))])
    def test_setup_then_release(self):
        d=Controller(faults=0)
        c.configure(d,p.SET_PID,4096,0,0,0,500)
        self.assertTrue(d.flags&64)
        c.release(d)
        self.assertEqual(d.flags&3,2)
        self.assertNotIn(p.ARM,[op for op,_ in d.writes])
    def test_release_waits_for_effective_enable(self):
        d=Controller(flags=192,faults=0)
        original=d.run_status
        calls=[0]
        def delayed():
            calls[0]+=1
            return dict(flags=128,pending_fault=0) if calls[0] in (2,3) else original()
        d.run_status=delayed
        self.assertEqual(c.release(d)["flags"]&3,2)
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(0,))])
    def test_physical_stop(self):
        d=Controller(flags=192);d.physical=False
        with self.assertRaises(ValueError):c.release(d)
        self.assertEqual(d.flags&3,0)
    def test_active_never_changes(self):
        d=Controller(flags=131)
        with self.assertRaises(ValueError):c.save(d)
        self.assertEqual(d.writes,[])
    def test_electrical_fault_never_saves(self):
        d=Controller(faults=24)
        with self.assertRaises(ValueError):c.save(d)
        self.assertNotIn(p.SAVE_SETTINGS,[op for op,_ in d.writes])
    def test_first_sweep_program_prepares_storage(self):
        d=Controller()
        self.assertEqual(c.prepare_lut(d,d.read(p.GET_DRIVE)),1)
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(1,)),(p.SAVE_SETTINGS,())])
        self.assertTrue(d.flags&64)
    def test_changed_drive_never_saves_for_lut(self):
        d=Controller()
        with self.assertRaises(ValueError):c.prepare_lut(d,(1,))
        self.assertNotIn(p.SAVE_SETTINGS,[op for op,_ in d.writes])
    def test_cancelled_lut_never_writes(self):
        d=Controller()
        with self.assertRaises(ValueError):c.prepare_lut(d,d.read(p.GET_DRIVE),lambda:True)
        self.assertEqual(d.writes,[])
    def test_initial_sweep_without_persistence(self):
        d=Controller(flags=196)
        result=c.begin_sweep(d,100)
        self.assertTrue(result[2])
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(0,)),(p.CAL_START,(100,))])
        self.assertEqual(d.generation,0)
    def test_storage_preflight_never_exposes_output_on_save_failure(self):
        class FlashFailure(Controller):
            def write(self,op,*args):
                if op==p.SAVE_SETTINGS:raise ValueError("flash refuses erase")
                super().write(op,*args)
        d=FlashFailure(flags=196)
        with self.assertRaisesRegex(ValueError,"flash refuses erase"):c.begin_sweep(d,100,verify_storage=True)
        self.assertEqual(d.writes,[])
        self.assertTrue(d.flags&64)
    def test_storage_preflight_then_sweep(self):
        d=Controller(flags=196)
        self.assertTrue(c.begin_sweep(d,100,verify_storage=True)[2])
        self.assertEqual(d.writes,[(p.SAVE_SETTINGS,()),(p.SET_ENABLE_HOLD,(0,)),(p.CAL_START,(100,))])
    def test_failed_release_restores_hold(self):
        d=Controller(flags=196);d.physical=False
        with self.assertRaises(ValueError):c.begin_sweep(d,100)
        self.assertTrue(d.flags&64)
        self.assertNotIn(p.CAL_START,[op for op,_ in d.writes])
    def test_start_only_manages_inhibit(self):
        self.assertEqual(c.sweep_checks([("External enable",False,""),("Current feedback",False,"")],{"flags":64}),[("External enable",True,""),("Current feedback",False,"")])

class DashboardMotionTests(unittest.TestCase):
    def test_pc_enable_preserves_selected_velocity(self):
        d=ConfigurationController(flags=172,faults=0);d.generation=1
        d.mode=2
        d.status=lambda:dict(state=0,mode=2,faults=0,position_lost=False)
        with patch("studio.commissioning.arm_motor",return_value=(d.status(),d.run_status())) as arm:
            c.enable_pc_control(d,mode=2)
            arm.assert_called_once_with(d)
        self.assertEqual(d.writes,[])
    def test_full_step_geometry_and_direction(self):
        d=ConfigurationController()
        with patch("studio.commissioning.directional_motion") as move:
            c.step_increment(d,10,1)
            move.assert_called_once_with(d,1,3277)
            move.reset_mock()
            drive=d.groups[p.GET_DRIVE]
            d.groups[p.GET_DRIVE]=drive[:5]+(50,)+drive[6:]
            c.step_increment(d,10,-1)
            move.assert_called_once_with(d,1,-1638)
            with self.assertRaises(ValueError):c.step_increment(d,0,1)
    def test_cancelled_jog_does_not_send(self):
        d=ConfigurationController()
        c.hold_jog(d,1000,lambda:True)
        self.assertEqual(d.writes,[])
    def test_renewable_jog_and_fault_interlock(self):
        d=ConfigurationController(flags=47,faults=0)
        d.status=lambda:dict(state=2,mode=1,faults=0,position_lost=False)
        c.hold_jog(d,-1000,lambda:False)
        self.assertEqual(d.writes,[(p.SET_RATE,(-1000,500))])
        d.status=lambda:dict(state=3,mode=1,faults=16,position_lost=True)
        with self.assertRaises(ValueError):c.hold_jog(d,-1000,lambda:False)
        self.assertEqual(len(d.writes),1)
