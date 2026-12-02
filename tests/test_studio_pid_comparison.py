import io
import unittest
from studio.pid_comparison import series,export

class ComparisonTests(unittest.TestCase):
    def test_direction_and_units(self):
        trial={"gains":(1,2,3),"score":1.0,"forward":{"trace":[(.1,256,100,16384)],"target":16384},"reverse":{"trace":[(.2,-256,-100,-16384)],"target":-16384}}
        self.assertEqual(series(trial,"Forward","Position (deg)"),[(.1,90.)])
        self.assertEqual(series(trial,"Reverse","Demand (raw)"),[(.2,-100)])
        self.assertEqual(series(trial,"Reverse","Following error (deg)"),[(.2,-1.40625)])
        out=io.StringIO();export(out,{"objective":"Balanced","trials":[trial]})
        self.assertIn("seconds_after_ack",out.getvalue())
        self.assertIn("reverse,1.0,-16384,0.2,-256,-100,-16384",out.getvalue())
