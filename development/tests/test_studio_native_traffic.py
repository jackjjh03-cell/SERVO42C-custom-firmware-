"""Native connection attempts must survive closing/replacing the serial client."""
import threading
import unittest
from types import SimpleNamespace
from studio.controller_dashboard import NativeDashboard
from studio.core.factory_studio import FactoryClient, packet
from studio.traffic import TrafficLog, export

class Port:
    def __init__(self,reply):
        self.reply=reply;self.timeout=.5;self.writes=[];self.closed=False
    def reset_input_buffer(self):pass
    def write(self,frame):self.writes.append(bytes(frame));return len(frame)
    def read(self,n):return self.reply[:n]
    def close(self):self.closed=True

class NativeTrafficTest(unittest.TestCase):
    def test_failed_probe_retained_across_reopen(self):
        ports=[Port(b''),Port(packet(0xe0,0,0,0,2))]
        session=SimpleNamespace(app=SimpleNamespace(traffic=TrafficLog()),device='COM12',
            client=None,cancel=threading.Event(),opener=lambda _:FactoryClient(ports.pop(0)))
        session.read_initial=lambda:session.client.query(0)
        with self.assertRaisesRegex(IOError,'received 0'):
            NativeDashboard.open_readonly(session)
        first=session.client.port
        self.assertEqual(NativeDashboard.open_readonly(session),2)
        second=session.client.port
        second.close();session.client=None
        self.assertTrue(first.closed)
        expected=packet(0xe0,0x8d,0)
        self.assertEqual(first.writes,[expected]);self.assertEqual(second.writes,[expected])
        everything=export(session.app.traffic)
        self.assertIn('NATIVE TX attempted',everything)
        self.assertIn('E0 8D 00 6D',everything)
        self.assertIn('E0 00 00 00 02 E2',everything)
        self.assertIn('received 0',export(session.app.traffic,'Errors'))
        self.assertIn('received 0',export(session.app.traffic,'Important'))
        self.assertIn('NATIVE RX',export(session.app.traffic,'Background polling'))
        session.app.traffic.clear()
        self.assertNotIn('received 0',export(session.app.traffic))

if __name__=='__main__':unittest.main()
