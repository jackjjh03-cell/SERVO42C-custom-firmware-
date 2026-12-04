import unittest
from unittest.mock import Mock
from studio import current_vector as v, preferences

def result():
    return {"verified":True,"inhibit":0,"storage":0,"calibration":0,
            "vector_offsets":(2048,2040),"extension":{"gates":3,"cal_state":0},
            "data":{0:2,24:1,26:0,34:0,35:1,36:1,37:1,39:0,42:2000,43:2100}}

class CurrentVectorTests(unittest.TestCase):
    def test_offsets_and_invalid_feedback(self):
        r=result();self.assertEqual(v.sample(r),(48,-60))
        for patch in ({"verified":False},{"inhibit":1},{"storage":1},{"calibration":1},
                      {"vector_offsets":(0,2048)},{"vector_offsets":None},{"extension":{"gates":0,"cal_state":0}}):
            self.assertEqual(v.sample(dict(r,**patch)),(None,None))
        for field,value in ((24,0),(26,1),(34,1),(42,4096),(43,None)):
            bad=result();bad["data"][field]=value
            self.assertEqual(v.sample(bad),(None,None))
    def test_equal_radius_and_gaps(self):
        rows=[(0,3,4),(1,None,None),(2,-12,5),(3,0,0)]
        self.assertEqual(v.segments(rows),[[rows[0]],rows[2:]])
        self.assertEqual(v.window(rows,1),rows[2:])
        self.assertGreaterEqual(v.radius_for(rows),13)
        self.assertEqual(v.radius_for(rows,"Fixed radius","100"),100)
        for invalid in ("0","nan","inf","-1",""):
            with self.assertRaises(ValueError):v.radius_for(rows,"Fixed radius",invalid)
    def test_actual_arrow_and_no_stale_or_clamped_arrow(self):
        cv=Mock();cv.winfo_width.return_value=480;cv.winfo_height.return_value=300
        rows=[(0,30,40),(1,60,0)]
        v.draw(cv,rows,"Fixed radius","100")
        arrow=[c for c in cv.create_line.call_args_list if c.kwargs.get("tags")=="vector_arrow"]
        self.assertEqual(len(arrow),1)
        _,cx,cy,radius,limit=cv.vector_view
        self.assertAlmostEqual(arrow[0].args[2],cx+radius*.6)
        self.assertEqual(arrow[0].args[3],cy)
        for tail in ((2,200,0),(2,None,None)):
            cv.reset_mock()
            v.draw(cv,rows+[tail],"Fixed radius","100")
            self.assertFalse(any(c.kwargs.get("tags")=="vector_arrow" for c in cv.create_line.call_args_list))
        cv.reset_mock();v.draw(cv,rows,live=False)
        self.assertFalse(any(c.kwargs.get("tags")=="vector_arrow" for c in cv.create_line.call_args_list))
    def test_preferences(self):
        p=preferences.validate({"graph_view":"Current vector","vector_scale":"Fixed radius","vector_radius":"250","vector_trail":"Off","vector_rings":False,"vector_range":"30 s"})
        self.assertEqual((p["graph_view"],p["vector_scale"],p["vector_radius"],p["vector_trail"],p["vector_rings"],p["vector_range"]),("Current vector","Fixed radius","250","Off",False,"30 s"))
        self.assertEqual(preferences.validate({"vector_radius":"nan"})["vector_radius"],"512")
