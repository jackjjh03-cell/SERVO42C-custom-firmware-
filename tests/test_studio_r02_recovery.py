import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from studio.r02_recovery import make_native_image, prepare_native_image, verify_programmed, UPSTREAM
from tools.factory_core.export_application import encode,LIMIT
from tools.inspect_factory_backup import parse_hex

class NativeRecoveryTests(unittest.TestCase):
    def fixture(self):
        stock=bytearray(b"\xff"*65536)
        struct.pack_into("<II",stock,0,0x200015f8,0xc1)
        struct.pack_into("<HH",stock,0x7f94,1,1)
        for i in range(16384):struct.pack_into("<H",stock,0x8000+2*i,i*4)
        app=bytearray(stock[:LIMIT]);app[300]=0x32
        raw=encode(app).encode("ascii")
        sha=lambda x:hashlib.sha256(x).hexdigest()
        m={"upstream_commit":UPSTREAM,"application_limit":LIMIT,"reserved_start":LIMIT,
           "control_model_parity":True,"travel_limits":False,"factory_application_sha256":sha(stock[:LIMIT]),
           "application_sha256":sha(app),"hex_sha256":sha(raw)}
        return bytes(stock),raw,m
    def test_preserve_all_reserved_bytes(self):
        stock,raw,m=self.fixture()
        out,report=make_native_image(stock,stock,raw,m)
        self.assertEqual(parse_hex(out)[LIMIT:],stock[LIMIT:])
        self.assertEqual(report["application_sha256"],m["application_sha256"])
    def test_reject_mismatch_and_wrong_layout(self):
        stock,raw,m=self.fixture()
        other=bytearray(stock);other[0x7600]=0
        for a,b,r,manifest in ((stock,other,raw,m),(other,other,raw,m),(stock,stock,raw+b" ",m),(stock,stock,raw,dict(m,reserved_start=0x7600))):
            with self.assertRaises(ValueError):make_native_image(a,b,r,manifest)
    def test_post_flash_verification(self):
        stock,raw,m=self.fixture()
        out,_=make_native_image(stock,stock,raw,m)
        readback=parse_hex(out)
        self.assertTrue(verify_programmed(stock,stock,readback,raw,m)["matches"])
        for offset,field in ((300,"application_differences"),(LIMIT,"reserved_differences")):
            wrong=bytearray(readback);wrong[offset]^=1
            result=verify_programmed(stock,stock,wrong,raw,m)
            self.assertFalse(result["matches"])
            self.assertEqual(result[field],1)
        with self.assertRaises(ValueError):verify_programmed(stock,stock,readback[:-1],raw,m)
    def test_no_overwrite(self):
        stock,raw,m=self.fixture()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);a=root/"read1.bin";b=root/"read2.bin";out=root/"private.hex"
            a.write_bytes(stock);b.write_bytes(stock)
            (root/"R02-application.hex").write_bytes(raw);(root/"R02-BUILD.json").write_text(json.dumps(m))
            with self.assertRaises(ValueError):prepare_native_image(a,a,out,root)
            with self.assertRaises(ValueError):prepare_native_image(a,b,a,root)
            prepare_native_image(a,b,out,root)
            with self.assertRaises(ValueError):prepare_native_image(a,b,out,root)
            self.assertEqual(a.read_bytes(),stock);self.assertEqual(b.read_bytes(),stock)
            self.assertEqual(parse_hex(out.read_bytes())[LIMIT:],stock[LIMIT:])
