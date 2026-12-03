import struct
import unittest
from studio.core.inspect_factory_backup import inspect, parse_hex

def record(addr, kind, data):
    rec = bytes((len(data), addr >> 8, addr & 255, kind)) + data
    return b":" + (rec + bytes((-sum(rec) & 255,))).hex().encode() + b"\n"

class BackupInspectionTests(unittest.TestCase):
    def test_calibration(self):
        data = bytearray(b"\xff" * 65536)
        struct.pack_into("<II", data, 0, 0x20002000, 0x101)
        struct.pack_into("<HH", data, 0x7f94, 1, 1)
        for direction in (1, -1):
            struct.pack_into("<16384H", data, 0x8000,
                             *((4 * i * direction) & 65535 for i in range(16384)))
            result = inspect(bytes(data))
            self.assertTrue(result["vector_plausible"])
            self.assertTrue(result["lut_structure_plausible"])
            self.assertEqual(result["lut_winding_counts"], direction * 65536)
        data[0x7f94] = 0
        self.assertFalse(inspect(bytes(data))["lut_structure_plausible"])

    def test_hex(self):
        data = bytes(range(256)) * 256
        rows = [record(i, 0, data[i:i+32]) for i in range(0, 65536, 32)]
        eof = record(0, 1, b"")
        self.assertEqual(parse_hex(b"".join(rows) + eof), data)
        for invalid in (b"".join(rows[1:]) + eof,
                        rows[0] + b"".join(rows) + eof,
                        b":00000001FE\n",
                        b"".join(rows)):
            with self.assertRaises(ValueError):
                parse_hex(invalid)

if __name__ == "__main__":
    unittest.main()
