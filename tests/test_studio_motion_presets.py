import json
import pathlib
import tempfile
import unittest
from studio import motion_presets as m

class MotionPresetTests(unittest.TestCase):
    def test_round_trip_and_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=pathlib.Path(folder)/"motion-presets.json"
            self.assertEqual(m.load(path),{})
            presets={"Bench":dict(m.DEFAULT),"Fast":{"distance":90,"rate":5,"curve":"S-curve","ramp":4}}
            m.save(path,presets)
            self.assertEqual(m.load(path),presets)
            for key,value in (("rate",0),("rate",128),("rate",True),("ramp",13),("curve","Unsupported"),("distance",361),("distance",float("nan"))):
                bad=dict(m.DEFAULT);bad[key]=value
                with self.assertRaises(ValueError):m.save(path,{"Bad":bad})
                self.assertEqual(m.load(path),presets)
            with self.assertRaises(ValueError):m.save(path,{"Bench":m.DEFAULT,"bench":m.DEFAULT})
            self.assertEqual(m.load(path),presets)
            path.write_text('{"schema":"bad","presets":{}}',encoding="utf-8")
            with self.assertRaises(ValueError):m.load(path)
    def test_geometry_and_direction(self):
        p={"distance":90,"rate":5,"curve":"S-curve","ramp":4}
        self.assertEqual(m.preview(p,25,16)["pulses"],800)
        self.assertEqual(m.preview(p,50,16,-1)["revolutions"],-.25)
        with self.assertRaises(ValueError):m.preview(dict(p,distance=.001),25,1)
        with self.assertRaises(ValueError):m.preview(p,0,16)
