import unittest
from studio.r02_dashboard import read_snapshot, signed32

class Fake:
    abi=0x00010004
    def __init__(self):
        self.requests=[];self.mode=1;self.drive=0;self.bad=False
    def query(self,i):
        self.requests.append(("query",i))
        return {0:self.mode,7:1,19:65535,24:self.drive,35:1,36:1,37:1}.get(i,0)
    def report(self):return [self.query(i) for i in range(45)]
    def exchange(self,op,args,n):
        assert op==0x8d and n==4
        self.requests.append(("read",args[0]))
        return 2 if self.bad else 0
    def calibration_fault(self):return False
    def encoder_sample(self,mode):return (1.0,65536) if mode else None

class R02Tests(unittest.TestCase):
    def test_full_and_monitor_no_write(self):
        c=Fake()
        self.assertEqual(len(read_snapshot(c,True)["data"]),45)
        snap=read_snapshot(c)
        self.assertEqual(snap["sample"],(1.0,65536))
        self.assertEqual(snap["data"][24],0)
        self.assertTrue(all(kind in ("query","read") for kind,_ in c.requests))
        c.mode=0
        self.assertIsNone(read_snapshot(c)["sample"])
    def test_optional_failures_do_not_drop_connection(self):
        c=Fake()
        query=c.query
        def partial(i):
            if i in (21,27,42):raise IOError("unavailable")
            return query(i)
        c.query=partial
        c.encoder_sample=lambda mode:(_ for _ in ()).throw(IOError("encoder timeout"))
        snap=read_snapshot(c,True)
        self.assertIsNone(snap["data"][21])
        self.assertIsNone(snap["data"][27])
        self.assertIsNone(snap["data"][42])
        self.assertIsNone(snap["sample"])
        self.assertEqual(len(snap["warnings"]),4)
        self.assertEqual(snap["data"][24],0)
        c.query=lambda i:(_ for _ in ()).throw(IOError("essential timeout")) if i==24 else query(i)
        with self.assertRaisesRegex(IOError,"essential timeout"):read_snapshot(c)
    def test_bad_readback(self):
        c=Fake();c.bad=True
        self.assertFalse(read_snapshot(c)["verified"])
        c.bad=False;c.abi=0x10003
        self.assertTrue(read_snapshot(c)["verified"])
        c.abi=0x12345678
        self.assertFalse(read_snapshot(c)["verified"])
        c.exchange=lambda op,args,n:0x52303232 if args==[0xed] else 0
        self.assertTrue(read_snapshot(c)["verified"])
    def test_signed(self):
        self.assertEqual(signed32(0xffffffff),-1)

if __name__=="__main__":unittest.main()
