"""Compare Studio's plotted shaped pulse schedule with the actual C scheduler."""
import ctypes
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from studio.motion_plan import native_plan

ROOT=pathlib.Path(__file__).resolve().parents[1]
SOURCE=ROOT/"tools"/"factory_core"

class Profile(ctypes.Structure):
    _fields_=[(key,ctypes.c_uint32) for key in
              ("count","denominator","remainder","tick","effective")]+[
              ("ramp",ctypes.c_uint16),("shift",ctypes.c_uint8),("curve",ctypes.c_uint8)]

@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("clang"),
                     "Native C parity check runs on Linux with clang")
class NativeGraphParity(unittest.TestCase):
    def test_every_tick_matches_c_scheduler(self):
        with tempfile.TemporaryDirectory() as folder:
            library=pathlib.Path(folder)/"profile.so"
            subprocess.run(["clang","-std=c11","-O2","-Wall","-Wextra","-Werror",
                            "-shared","-fPIC",str(SOURCE/"factory_profile.c"),"-o",str(library)],check=True)
            c=ctypes.CDLL(str(library))
            ptr=ctypes.POINTER(Profile)
            c.factory_profile_begin.argtypes=[ptr,ctypes.c_uint32,ctypes.c_uint8,ctypes.c_uint8,ctypes.c_uint8]
            c.factory_profile_step.argtypes=[ptr]
            c.factory_profile_done.argtypes=[ptr]
            for fn in (c.factory_profile_begin,c.factory_profile_step,c.factory_profile_done):
                fn.restype=ctypes.c_uint8
            cases=((1,25,1,1),(90,25,16,5),(-45,50,32,31),
                   (360,50,256,127),(-360,25,256,1))
            for curve,name in ((1,"Trapezoid"),(2,"S-curve")):
                for shift in range(13):
                    for degrees,geometry,microsteps,rate in cases:
                        with self.subTest(curve=name,shift=shift,degrees=degrees,rate=rate):
                            preview=native_plan(degrees,geometry,microsteps,rate,name,shift)
                            state=Profile()
                            self.assertEqual(c.factory_profile_begin(ctypes.byref(state),preview["pulses"],rate,curve,shift),1)
                            actual=[]
                            for _ in range(preview["ticks"]):
                                self.assertFalse(c.factory_profile_done(ctypes.byref(state)))
                                actual.append(c.factory_profile_step(ctypes.byref(state)))
                            self.assertTrue(c.factory_profile_done(ctypes.byref(state)))
                            self.assertEqual(actual,preview["schedule"])
                            self.assertEqual(state.remainder,0)
                            self.assertEqual(sum(actual),preview["pulses"])
