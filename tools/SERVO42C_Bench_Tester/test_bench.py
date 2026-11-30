import unittest
from bench_protocol import command,parse_status
from bench_guides import TESTS
class Tests(unittest.TestCase):
    def test_command(self):
        self.assertEqual(command(200,200,'-',True),'MOVE 200 200 -')
        self.assertEqual(command(100,100,'+'),'PULSE 100 100 +')
        for args in [(0,100,'+'),(1,5001,'+'),(1000,20,'+'),(1000,100,'+',True),(1,100,'x')]:
            with self.assertRaises(ValueError):command(*args)
    def test_status(self):
        self.assertEqual(parse_status('STATUS ms=10 sent=2 remaining=0 running=0 EN=INACTIVE'),(10,2,0,0,'INACTIVE'))
        self.assertIsNone(parse_status('garbage'))
    def test_presets(self):
        for kind,n,hz,d,_ in TESTS.values():
            if kind in ('PULSE','MOVE'):command(n,hz,d,kind=='MOVE')
if __name__=='__main__':unittest.main()
