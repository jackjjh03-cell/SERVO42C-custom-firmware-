import unittest
from studio.native_timing import TimingObservation,physical_summary,physical_points,rpm_to_native,design_to_native
from studio.motion_plan import native_plan

class TimingTests(unittest.TestCase):
    def test_stable_reverse_wrap(self):
        o=TimingObservation()
        for i in range(5):o.observe(i*.5,(100-i*250*3)&0xffffffff,3,-1)
        self.assertAlmostEqual(o.estimate["hz"],500)
        self.assertEqual(o.estimate["intervals"],4)
        self.assertAlmostEqual(o.estimate["span"],2)
        p=native_plan(90,25,16,5,"S-curve",4)
        s=physical_summary(p,o.estimate["hz"])
        self.assertAlmostEqual(s["seconds"],p["ticks"]/500)
        self.assertAlmostEqual(s["peak_rpm"],60*500*p["peak"]/3200)
    def test_no_mixed_or_stale_segments(self):
        o=TimingObservation()
        for i in range(5):o.observe(i*.5,0,1,1)
        self.assertIsNone(o.estimate)
        for i in range(5):o.observe(10+i*.5,100+i*250,1,1)
        self.assertAlmostEqual(o.estimate["hz"],500)
        o.end_segment()
        self.assertEqual(len(o.intervals),0)
        self.assertIsNotNone(o.estimate)
        o.clear()
        self.assertIsNone(o.estimate)
        for i in range(6):o.observe(i*.5,100+i*250,1+i,1)
        self.assertIsNone(o.estimate)
    def test_inconsistent_samples_rejected(self):
        o=TimingObservation()
        for i,c in enumerate((0,250,500,1500,1750,2000)):o.observe(i*.5,c,1,1)
        self.assertIsNone(o.estimate)
        with self.assertRaises(ValueError):physical_summary({"kind":"design"},500)

    def test_confirmed_physical_axes(self):
        for direction in (-1,1):
            p=native_plan(direction*90,25,16,5,"S-curve",4)
            points=physical_points(p,500)
            self.assertEqual(len(points),len(p["points"]))
            for (tick,pos,rate,accel),(sec,rev,rpm,ramp) in zip(p["points"],points):
                self.assertAlmostEqual(sec,tick/500)
                self.assertEqual(rev,pos)
                self.assertAlmostEqual(rpm,rate*60*500/3200)
                self.assertAlmostEqual(ramp,accel*60*500**2/3200)
            self.assertEqual(points[-1][1],p["revolutions"])
        for invalid in (None,0,float("nan"),float("inf"),20001):
            with self.assertRaises(ValueError):physical_points(p,invalid)
    def test_factory_rounded_scaling(self):
        for geometry in (25,50):
            for microsteps in (3,37,127,255):
                plan=native_plan(360,geometry,microsteps,5,"Constant",0)
                factor=((8192+microsteps//2)//microsteps)*microsteps/8192
                self.assertEqual(plan["pulses"],geometry*8*microsteps)
                self.assertAlmostEqual(plan["target_revolutions"],factor)
                self.assertAlmostEqual(physical_points(plan,500)[-1][1],factor)
                self.assertAlmostEqual(physical_summary(plan,500)["peak_rpm"],60*500*5*factor/plan["ppr"])
                conversion=rpm_to_native(5*60*500*factor/plan["ppr"]+.00001,geometry,microsteps,500)
                self.assertEqual(conversion["rate"],5)
    def test_confirmed_rpm_conversion(self):
        # 3200 pulses/rev, 500 Hz => 9.375 RPM per rate unit.
        result=rpm_to_native(50,25,16,500)
        self.assertEqual(result["rate"],5)
        self.assertAlmostEqual(result["rpm"],46.875)
        self.assertEqual(rpm_to_native(9.375,25,16,500)["rate"],1)
        for speed in (0,9,1001,"nan","inf","bad"):
            with self.assertRaises(ValueError):rpm_to_native(speed,25,16,500)
        with self.assertRaises(ValueError):rpm_to_native(1000,50,256,500)
        for hz in (0,None,float("nan"),20001):
            with self.assertRaises(ValueError):rpm_to_native(50,25,16,hz)
        self.assertEqual(rpm_to_native(127*60*100/3200,25,16,100)["rate"],127)

    def test_design_conversion(self):
        for curve in ("Trapezoid","S-curve"):
            for independent in (False,True):
                v=design_to_native(.25,60,300,150,curve,25,16,500,independent)
                self.assertLessEqual(v["peak_rpm"],60)
                self.assertLessEqual(v["accel_envelope"],300)
                self.assertLessEqual(v["decel_envelope"],150)
                if not independent:self.assertEqual(v["ramp"],v["decel"])
                p=native_plan(v["distance"],25,16,v["rate"],curve,v["ramp"],v["decel"])
                self.assertEqual(p["pulses"],800)
                self.assertAlmostEqual(v["seconds"],p["ticks"]/500)
        for distance,rpm,a,b in ((2,60,300,150),(.25,1,300,150),(.25,60,.000001,.000001)):
            with self.assertRaises(ValueError):design_to_native(distance,rpm,a,b,"Trapezoid",25,16,500,True)

    def test_physical_design_distance_uses_factory_scale(self):
        from tools.factory_core.factory_motion import native_pulse_scale
        for geometry in (25,50):
            for micro in (3,37,127,255):
                scale=native_pulse_scale(geometry,micro)
                for curve in ("Trapezoid","S-curve"):
                    v=design_to_native(.75,120,1000,800,curve,geometry,micro,500,True)
                    p=native_plan(v["distance"],geometry,micro,v["rate"],curve,v["ramp"],v["decel"])
                    self.assertLessEqual(abs(p["target_revolutions"]-.75),scale/(2*geometry*65536)+1e-12)
                    self.assertAlmostEqual(v["distance_error_rev"],p["target_revolutions"]-.75)
                    self.assertLessEqual(v["peak_rpm"],120)
        with self.assertRaisesRegex(ValueError,"not representable"):
            design_to_native(1,120,1000,800,"Trapezoid",25,255,500,True)
