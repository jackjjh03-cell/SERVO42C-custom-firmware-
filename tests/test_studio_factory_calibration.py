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

    def test_offline_recovery_image(self):
        from studio.recovery_image import make_image,encode_hex
        from tools.inspect_factory_backup import parse_hex
        from studio.protocol import crc16
        d=backup();app=bytes(d[:0x7600]);image,info=make_image(bytes(d),app,1200)
        self.assertEqual(image[:0x7600],app)
        self.assertEqual(image[0x7a00:],d[0x7a00:])
        self.assertEqual(parse_hex(encode_hex(image)),image)
        for i,offset in enumerate((0x7600,0x7800),1):
            record=image[offset:offset+100]
            self.assertEqual(struct.unpack_from("<IHHI",record),(0x3156534f,3,100,i))
            self.assertEqual(struct.unpack_from("<IBB",record,90),(int(info["lut_crc"],16),2,3))
            self.assertEqual(struct.unpack_from("<HH",record,96),(crc16(record[:96]),0xa55a))
        with self.assertRaises(ValueError):make_image(bytes(d),app,3001)
        with self.assertRaises(ValueError):make_image(bytes(d),app[:-1],1200)
