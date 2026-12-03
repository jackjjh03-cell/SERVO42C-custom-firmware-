import unittest
from studio.factory_motion import plan_increment, pulses_per_revolution
from studio.core.factory_motion import absolute_increment,native_pulse_scale,nominal_encoder_delta,absolute_pulses,absolute_segment,NATIVE_FINITE_MAX_PULSES

class FactoryMotionTests(unittest.TestCase):
    def test_factory_geometry(self):
        self.assertEqual(pulses_per_revolution(25, 16), 3200)
        self.assertEqual(pulses_per_revolution(50, 16), 6400)
        self.assertEqual(pulses_per_revolution(50, 256), 102400)
    def test_exact_native_motion_fields(self):
        self.assertEqual(plan_increment(90, 25, 16, 1), (bytes.fromhex("81 00000320"), 800))
        self.assertEqual(plan_increment(-90, 25, 16, 1), (bytes.fromhex("01 00000320"), 800))
        self.assertEqual(plan_increment(360, 50, 16, 127), (bytes.fromhex("ff 00001900"), 6400))
    def test_absolute_encoder_quantization(self):
        for geometry in (25,50):
            for micro in (1,3,16,37,127,255,256):
                scale=native_pulse_scale(geometry,micro)
                for delta in (-32000,-12345,-1,0,1,12345,32000):
                    angle,count,residual=absolute_increment(delta,geometry,micro)
                    self.assertLessEqual(abs(residual),scale/(2*geometry)+.5)
                    if count:
                        args,n=plan_increment(angle,geometry,micro,5)
                        self.assertEqual(n,count)
                        self.assertEqual(bool(args[0]&128),delta>0)
                        self.assertEqual(residual,delta-nominal_encoder_delta(count if delta>0 else -count,geometry,micro))
                    else:self.assertEqual(angle,0)
        for delta in (65537,-65537,True,1.2):
            with self.assertRaises(ValueError):absolute_increment(delta,25,16)
    def test_multi_turn_absolute_pulse_encoding(self):
        for g in (25,50):
            for m in (1,16,37,256):
                for delta in (-655360,655360,65537):
                    total=absolute_pulses(delta,g,m)
                    count=min(abs(total),NATIVE_FINITE_MAX_PULSES)
                    angle=absolute_segment(count if total>0 else -count,g,m)
                    args,n=plan_increment(angle,g,m,3,absolute=True)
                    self.assertEqual(n,count)
                    self.assertEqual(bool(args[0]&128),delta>0)
        self.assertEqual(absolute_pulses(655360,25,16),32000)
        with self.assertRaises(ValueError):absolute_segment(102401,25,16)
    def test_reject_invalid_inputs(self):
        for angle in (0, 361, -361, "NaN", "Infinity", "bad", 0.00001):
            with self.assertRaises(ValueError):plan_increment(angle, 25, 16, 1)
        for g,m,s in ((0,16,1),(25,0,1),(25,257,1),(25,16,0),(25,16,128),(25,16,True)):
            with self.assertRaises(ValueError):plan_increment(1,g,m,s)
if __name__ == "__main__":unittest.main()
