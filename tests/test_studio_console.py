import unittest
from studio import console,traffic,protocol as p

class ConsoleTests(unittest.TestCase):
    def test_commands_and_range(self):
        self.assertEqual(console.parse("GET_DRIVE"),(p.GET_DRIVE,()))
        self.assertEqual(console.parse("0x1c"),(p.GET_DRIVE,()))
        self.assertEqual(console.parse("31 -200, 0"),(p.SET_RATE,(-200,0)))
        self.assertEqual(console.parse("SET_DRIVE 16 1000 400 286 300 25 0 600 0")[1][2],400)
        for text in ("","GET_DRIVE 1","99","ARM 2","CAL_START 100","LUT_WRITE 0 1","SET_RATE 1 -1","SET_ENABLE_HOLD 2","SELECT_MODE 6","SET_DRIVE 16 1000 3001 286 300 25 0 600 0"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):console.parse(text)
    def test_logging_retention_and_filters(self):
        log=traffic.TrafficLog(capacity=3,important_capacity=2)
        log.record("console","TX",p.GET_DRIVE,7,p.frame(7,p.GET_DRIVE))
        log.record("console","RX",p.GET_DRIVE|128,7,p.frame(7,p.GET_DRIVE|128,b"\x02"),error=True)
        for _ in range(8):log.record("poll","TX",p.STATUS,8,p.frame(8,p.STATUS))
        rows,evictions,important_evictions,_=log.snapshot()
        self.assertEqual(len(rows),5)
        self.assertEqual(evictions,7)
        self.assertEqual(important_evictions,0)
        self.assertEqual(len(list(traffic.select(rows,"Important"))),2)
        self.assertEqual(len(list(traffic.select(rows,"Errors"))),1)
        self.assertEqual(len(list(traffic.select(rows,"Console","GET_DRIVE"))),2)
        self.assertIn("status=2 (rejected)",traffic.export(log))
        self.assertIn("HEX A5 5A",traffic.export(log))
        log.clear();self.assertFalse(log.snapshot()[0])
