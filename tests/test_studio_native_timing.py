import unittest
from studio.native_timing import TimingObservation,physical_summary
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
