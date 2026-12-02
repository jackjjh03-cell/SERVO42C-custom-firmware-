import unittest
from studio.motion_plan import native_plan,design_plan

class MotionPlannerTests(unittest.TestCase):
    def test_exact_native_schedule(self):
        for curve in ("Constant","Trapezoid","S-curve"):
            for shift in (0,4,12):
                for rate in (1,5,127):
                    p=native_plan(90,25,16,rate,curve,shift)
                    self.assertEqual(p["pulses"],800)
                    self.assertEqual(sum(p["schedule"]),800)
                    self.assertLessEqual(max(p["schedule"]),rate)
                    self.assertAlmostEqual(p["points"][-1][1],.25)
    def test_native_short_move_and_bounds(self):
        p=native_plan(-360,50,256,127,"S-curve",12)
        self.assertEqual(sum(p["schedule"]),102400)
        self.assertEqual(p["revolutions"],-1)
        with self.assertRaises(ValueError):native_plan(361,25,16,1,"Constant",0)
        with self.assertRaises(ValueError):native_plan(90,25,16,128,"Constant",0)
    def test_design_independent_ramps(self):
        p=design_plan(6,120,540,180)
        self.assertAlmostEqual(p["peak"],120)
        self.assertAlmostEqual(p["accel_time"],120/540)
        self.assertAlmostEqual(p["decel_time"],120/180)
        self.assertAlmostEqual(p["points"][-1][1],6)
        self.assertAlmostEqual(p["points"][-1][2],0)
        short=design_plan(.01,600,60,90)
        self.assertLess(short["peak"],600)
        with self.assertRaises(ValueError):design_plan(0,120,240,180)
