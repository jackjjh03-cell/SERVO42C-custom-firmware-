import unittest
from studio.factory_motion import plan_increment, pulses_per_revolution

class FactoryMotionTests(unittest.TestCase):
    def test_factory_geometry(self):
        self.assertEqual(pulses_per_revolution(25, 16), 3200)
        self.assertEqual(pulses_per_revolution(50, 16), 6400)
        self.assertEqual(pulses_per_revolution(50, 256), 102400)
    def test_exact_native_motion_fields(self):
        self.assertEqual(plan_increment(90, 25, 16, 1), (bytes.fromhex("81 00000320"), 800))
        self.assertEqual(plan_increment(-90, 25, 16, 1), (bytes.fromhex("01 00000320"), 800))
        self.assertEqual(plan_increment(360, 50, 16, 127), (bytes.fromhex("ff 00001900"), 6400))
    def test_reject_invalid_inputs(self):
        for angle in (0, 361, -361, "NaN", "Infinity", "bad", 0.00001):
            with self.assertRaises(ValueError):plan_increment(angle, 25, 16, 1)
        for g,m,s in ((0,16,1),(25,0,1),(25,257,1),(25,16,0),(25,16,128),(25,16,True)):
            with self.assertRaises(ValueError):plan_increment(1,g,m,s)
if __name__ == "__main__":unittest.main()
