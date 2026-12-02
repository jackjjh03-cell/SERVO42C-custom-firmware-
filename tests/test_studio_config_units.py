import unittest
from studio import config_units as u

class ConfigurationUnits(unittest.TestCase):
    def test_roundtrip(self):
        for key in u.FIELDS:
            for raw in (0,1,17,100,32768,65536,100000000,2147483647):
                self.assertEqual(u.native(key,u.display(key,raw)),raw,(key,raw))
        for raw in (-2147483648,-65536,-1):
            self.assertEqual(u.native(("Travel",0),u.display(("Travel",0),raw)),raw)
    def test_values(self):
        self.assertEqual(u.native(("Motion",0),"60"),65536)
        self.assertEqual(u.native(("Drive",4),"25"),300)
        self.assertEqual(u.native(("PID",0),"1"),4096)
        self.assertEqual(u.native(("Protection",3),"50"),500)
        for invalid in ("NaN","Infinity","1e999999999","abc","0.0000000001"):
            with self.assertRaises(ValueError):u.native(("Motion",0),invalid)
