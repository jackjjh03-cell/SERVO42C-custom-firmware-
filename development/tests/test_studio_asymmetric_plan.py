"""Compare native Python preview with the independent-ramp C candidate."""
import ctypes
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from studio.motion_plan import native_plan
from studio import motion_presets

class Profile(ctypes.Structure):
    _fields_=[(n,ctypes.c_uint32) for n in ("count","denominator","remainder","tick","cruise_end","end")]+[(n,ctypes.c_uint16) for n in ("up","down")]+[(n,ctypes.c_uint8) for n in ("up_shift","down_shift","curve")]

class PreviewTests(unittest.TestCase):
    def test_legacy_presets(self):
        p=dict(motion_presets.DEFAULT)
        self.assertEqual(motion_presets.validate(p),p)
        self.assertEqual(motion_presets.preview(p,25,16)["schedule"],motion_presets.preview(dict(p,decel=p["ramp"]),25,16)["schedule"])
        with self.assertRaises(ValueError):motion_presets.validate(dict(p,decel=13))
    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("clang"),"requires clang")
    def test_compiled_candidate_parity(self):
        source=pathlib.Path(__file__).resolve().parents[2]/"development"/"firmware"
        with tempfile.TemporaryDirectory() as folder:
            lib=pathlib.Path(folder)/"profile.so"
            subprocess.run(["clang","-shared","-fPIC","-O2",str(source/"research_asymmetric_profile.c"),"-o",str(lib)],check=True)
            c=ctypes.CDLL(str(lib))
            c.asymmetric_begin.argtypes=[ctypes.POINTER(Profile),ctypes.c_uint32]+[ctypes.c_uint8]*4
            c.asymmetric_begin.restype=ctypes.c_uint8
            c.asymmetric_step.argtypes=[ctypes.POINTER(Profile)]
            c.asymmetric_step.restype=ctypes.c_uint8
            c.asymmetric_done.argtypes=[ctypes.POINTER(Profile)]
            c.asymmetric_done.restype=ctypes.c_uint8
            for curve in ("Trapezoid","S-curve"):
                for up,down in ((0,12),(12,0),(2,4),(4,2),(8,11),(11,8),(12,12)):
                    for degrees,geom,micro,rate in ((90,25,16,5),(-45,50,16,3),(360,50,256,127),(1.8,25,1,1)):
                        preview=native_plan(degrees,geom,micro,rate,curve,up,down)
                        state=Profile()
                        self.assertTrue(c.asymmetric_begin(ctypes.byref(state),preview["pulses"],rate,1 if curve=="Trapezoid" else 2,up,down))
                        for expected in preview["schedule"]:
                            self.assertFalse(c.asymmetric_done(ctypes.byref(state)))
                            self.assertEqual(c.asymmetric_step(ctypes.byref(state)),expected)
                        self.assertTrue(c.asymmetric_done(ctypes.byref(state)))
