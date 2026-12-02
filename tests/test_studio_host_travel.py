import unittest
from tools.factory_core.host_travel import TravelWindow

class TravelTests(unittest.TestCase):
    def test_nominal_quantized_window(self):
        w=TravelWindow(-65536,65536)
        self.assertEqual(w.check(0,800,3200,1),16384)
        self.assertEqual(w.check(0,800,3200,-1),-16384)
        for p,n,d in ((0,3200,1),(0,3200,-1),(65537,1,-1),(-65537,1,1)):
            with self.assertRaises(ValueError):w.check(p,n,3200,d)
    def test_bad_bounds(self):
        for lower,upper in ((None,1),(0,0),(1,0),(0,730),(0,(1<<30)+1)):
            with self.assertRaises(ValueError):TravelWindow(lower,upper)
    def test_rounding_outward(self):
        w=TravelWindow(-1000,1000)
        self.assertEqual(w.check(0,1,102400,1),1)
