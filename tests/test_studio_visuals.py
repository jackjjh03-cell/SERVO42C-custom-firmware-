import unittest
from studio import visuals,protocol as p

class Fake:
    def read(self,op):
        return {p.GET_BENCH:(0,)*18+(2,),p.GET_DRIVE:(16,1000,500,2048,300,25,0,600,0),p.GET_STORAGE:(0,0,0),p.GET_LIMITS:(-100,100,0)}[op]
    def status(self):return {"state":3,"faults":8}
    def run_status(self):return {"flags":2,"pending_fault":0}

class VisualTests(unittest.TestCase):
    def test_pid_curve(self):
        rows=visuals.pid_curve((4096,0,0,0,500))
        self.assertEqual(rows[0][-1],500)
        self.assertEqual(rows[-1][-1],0)
        self.assertTrue(all(abs(row[-1])<=500 for row in rows))
    def test_stale_feedback(self):
        self.assertIsNone(visuals.phase_feedback((0,)*18+(2,))[1])
    def test_readiness(self):
        checks,limit=visuals.calibration_checks(Fake(),100)
        self.assertEqual(limit,500)
        self.assertEqual([name for name,ok,_ in checks if not ok],["Current feedback","Settings saved"])
