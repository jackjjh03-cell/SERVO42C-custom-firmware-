import io
import unittest
from studio.current_calibration import fit,parse_points,export

class CurrentCalibration(unittest.TestCase):
    def test_linear_and_range(self):
        p=parse_points("-200,-400\n-100,-200\n0,0\n100,200\n200,400")
        f=fit(1,p)
        self.assertAlmostEqual(f.milliamps_per_count,2)
        self.assertAlmostEqual(f.estimate(-50),-100)
        self.assertAlmostEqual(f.rms_error_milliamps,0)
        with self.assertRaises(ValueError):f.estimate(201)
        out=io.StringIO();export(out,1,p,f)
        self.assertIn("independently_measured_mA",out.getvalue())
    def test_bad_data(self):
        for p in ([(0,0)]*5, [(-200,-400),(-100,-200),(0,0),(100,200),(200,1000)],
                  [(-200,400),(-100,200),(0,0),(100,-200),(200,-400)],
                  [(-200,-400),(-100,-200),(0,float("nan")),(100,200),(200,400)],
                  [(0,0),(100,200),(200,400),(300,600),(400,800)]):
            with self.assertRaises(ValueError):fit(1,p)
        with self.assertRaises(ValueError):parse_points("100")
