import struct
import unittest
from studio.factory_calibration import extract_factory_calibration

def backup():
    d=bytearray(b"\xff"*65536)
    struct.pack_into("<II",d,0,0x200015f8,0xc1)
    a=0x7c00+7*64
    struct.pack_into("<H",d,a,16)
    struct.pack_into("<H",d,a+32,25)
    struct.pack_into("<H",d,a+54,1)
    struct.pack_into("<HH",d,0x7f94,1,1)
    struct.pack_into("<16384H",d,0x8000,*[(i*4+12345)&65535 for i in range(16384)])
    return d

class FactoryCalibrationTests(unittest.TestCase):
    def test_extract(self):
        d=backup();t=extract_factory_calibration(bytes(d))
        self.assertEqual(t.geometry,25)
        self.assertEqual(t.lut,bytes(d[0x8000:]))
        self.assertEqual(len(t.crc),8)
    def test_reject_invalid(self):
        for addr,value in ((0x7f94,0xffff),(0x7c00+7*64+54,0),(0x7c00+7*64+32,17),(0x8002,12344)):
            d=backup();struct.pack_into("<H",d,addr,value)
            with self.assertRaises(ValueError):extract_factory_calibration(bytes(d))
    def test_partial(self):
        with self.assertRaises(ValueError):extract_factory_calibration(bytes(backup()[:-1]))
    def test_interrupted_settings_slot_does_not_hide_previous_geometry(self):
        d=backup()
        d[0x7d80:0x7dc0]=d[0x7dc0:0x7e00]
        struct.pack_into("<H",d,0x7dc0+54,0xffff)
        struct.pack_into("<H",d,0x7dc0+32,50)
        self.assertEqual(extract_factory_calibration(bytes(d)).geometry,25)

