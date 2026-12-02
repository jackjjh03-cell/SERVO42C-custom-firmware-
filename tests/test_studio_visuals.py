import unittest
from studio import visuals,protocol as p
from studio.client import DeviceRejected

class Fake:
    def read(self,op):
        if op==p.CAL_READINESS:raise DeviceRejected(op,3)
        return {p.GET_BENCH:(0,)*17+(2,),p.GET_DRIVE:(16,1000,500,2048,300,25,0,600,0),p.GET_STORAGE:(0,0,0),p.GET_LIMITS:(-100,100,0)}[op]
    def status(self):return {"state":3,"faults":8}
    def run_status(self):return {"flags":2,"pending_fault":0}

class VisualTests(unittest.TestCase):
    def test_pid_curve(self):
        rows=visuals.pid_curve((4096,0,0,0,500))
        self.assertEqual(rows[0][-1],500)
        self.assertEqual(rows[-1][-1],0)
        self.assertTrue(all(abs(row[-1])<=500 for row in rows))
    def test_pid_preview_does_not_zero_moving_sample(self):
        rows=visuals.pid_curve((0,0,4096,2,500))
        self.assertEqual(rows[130][-1],-10)
        self.assertEqual(rows[131][-1],0)
    def test_sweep_curve_wrap_and_reverse(self):
        self.assertEqual(visuals.sweep_curves([]),([],[]))
        for sign in (1,-1):
            samples=[(16380+sign*(i if i<=200 else 400-i)*16384//200)&16383 for i in range(401)]
            a,b=visuals.sweep_curves(samples)
            self.assertEqual((a[0],a[-1],b[0],b[-1]),((0,0),(360,360),(360,360),(0,0)))
            self.assertEqual((len(a),len(b)),(201,201))
    def test_stale_feedback(self):
        self.assertIsNone(visuals.phase_feedback((0,)*17+(2,))[1])
    def test_readiness(self):
        checks,limit=visuals.legacy_checks(Fake(),100)
        self.assertEqual(limit,500)
        self.assertEqual([name for name,ok,_ in checks if not ok],["Current feedback","Settings saved"])
    def test_authoritative_mask(self):
        checks=visuals.firmware_checks(16|256,500,100)
        self.assertEqual([name for name,ok,_ in checks if not ok],["Current feedback","Settings loaded at boot"])
        self.assertFalse(visuals.firmware_checks(0,500,501)[-1][1])
        self.assertNotIn('Settings loaded at boot',[name for name,_,_ in visuals.firmware_checks(0,500,100)])
        self.assertTrue(all(ok for _,ok,_ in visuals.firmware_checks(0,500,100)))

    def test_storage_preflight(self):
        status={"state":3,"faults":8}
        run={"flags":0,"pending_fault":0}
        self.assertEqual(visuals.storage_blockers(status,run),[])
        self.assertIn("Effective EN",visuals.storage_blockers(status,dict(run,flags=2))[0])
        self.assertTrue(visuals.storage_blockers(dict(status,faults=16),run))
        self.assertTrue(visuals.storage_blockers(status,dict(run,pending_fault=32)))
        self.assertTrue(visuals.storage_blockers(status,dict(run,flags=16)))
    def test_next_action(self):
        self.assertIn("Current feedback",visuals.next_action({"faults":8},{"flags":0}))
        self.assertIn("Calibrate motor",visuals.next_action({"faults":8},{"flags":4,"pending_fault":0}))

    def test_relative_hold_does_not_require_absolute_reference(self):
        self.assertIn("Relative Step/Dir enabled",visuals.next_action({"faults":0,"mode":0,"position_lost":0},{"flags":15,"pending_fault":0}))
        self.assertIn("reference unconfirmed",visuals.next_action({"faults":0,"mode":1,"position_lost":0},{"flags":14,"pending_fault":0}))
