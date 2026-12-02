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

    def test_design_s_curve(self):
        for distance,rpm,accel,decel in ((6,120,540,180),(.01,600,60,90),(.5,600,60,1200)):
            p=design_plan(distance,rpm,accel,decel,"S-curve")
            points=p["points"]
            self.assertAlmostEqual(points[0][2],0)
            self.assertAlmostEqual(points[0][3],0)
            self.assertAlmostEqual(points[-1][1],distance)
            self.assertAlmostEqual(points[-1][2],0)
            self.assertAlmostEqual(points[-1][3],0)
            self.assertAlmostEqual(max(q[3] for q in points),accel)
            self.assertAlmostEqual(min(q[3] for q in points),-decel)
            self.assertLessEqual(p["peak"],rpm+1e-9)
            self.assertTrue(all(b[1]>=a[1]-1e-10 for a,b in zip(points,points[1:])))
            self.assertAlmostEqual(p["peak"]/60*(p["cruise_time"]+.5*(p["accel_time"]+p["decel_time"])),distance)
            self.assertAlmostEqual(p["accel_time"],1.5*p["peak"]/accel)
            self.assertAlmostEqual(p["decel_time"],1.5*p["peak"]/decel)
        with self.assertRaises(ValueError):design_plan(1,120,240,180,"Unknown")
