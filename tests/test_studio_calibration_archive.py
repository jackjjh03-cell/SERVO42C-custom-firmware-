import json
import unittest
from studio import calibration_archive as a

class CalibrationArchiveTests(unittest.TestCase):
    def test_roundtrip_both_directions(self):
        for sign in (1,-1):
            knots=[(12000+sign*(i*16384//200))%16384 for i in range(200)]
            doc=a.decode(a.encode(knots,25,"Bench motor A"))
            self.assertEqual(doc["knots"],knots)
            self.assertEqual(doc["geometry"],25)
    def test_corruption_and_provenance_rejected(self):
        knots=[i*16384//200 for i in range(200)]
        doc=a.document(knots,25,"Bench A")
        for key,value in (("geometry",50),("assembly","Bench B"),("sha256","bad"),("knots",knots[:-1]),("knots",[0]*200)):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):a.decode(json.dumps(dict(doc,**{key:value})))
        with self.assertRaises(ValueError):a.encode(knots,12,"Bench A")
        with self.assertRaises(ValueError):a.encode(knots,25,"")
