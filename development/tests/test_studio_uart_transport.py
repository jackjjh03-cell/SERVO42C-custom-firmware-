import unittest
from threading import Event
from types import SimpleNamespace
from tools.factory_core.factory_studio import FactoryClient

class Transport(FactoryClient):
    def __init__(self):
        self.port=SimpleNamespace(baudrate=115200,reset_input_buffer=lambda:None)
        self.address=0xe0;self.echo=False;self.actual=(115200,0xe0)
        self.writes=[];self.commit=True;self.support=True;self.safe=True
    def identify(self):
        if (self.port.baudrate,self.address)!=self.actual:raise IOError("wrong endpoint")
        return 2
    def disabled(self):
        if not self.safe:raise ValueError("not disabled")
    def query(self,i):
        self.identify()
        return self.actual[i-1]
    def exchange(self,op,args,n):
        if op==0x8d:
            self.identify()
            return {0xe7:0x55415231 if self.support else 0xffffffff,0xfb:1,0xf2:0}[args[0]]
        self.identify();self.writes.append((op,args))
        if self.commit:
            if op==0x8a:self.actual=((9600,19200,25000,38400,57600,115200)[args[0]-1],self.actual[1])
            elif op==0x8b:self.actual=(self.actual[0],0xe0+args[0])
        raise IOError("reply at new endpoint")
class TransportTests(unittest.TestCase):
    def test_baud_and_address(self):
        c=Transport()
        self.assertEqual(c.change_transport(19200,0xe0),(19200,0xe0))
        self.assertEqual(c.change_transport(19200,0xe9),(19200,0xe9))
        self.assertEqual(c.writes,[(0x8a,[2]),(0x8b,[9])])
    def test_rejected_setter_no_retry(self):
        c=Transport();c.commit=False
        with self.assertRaisesRegex(IOError,"retained original"):c.change_transport(19200,0xe0)
        self.assertEqual(c.writes,[(0x8a,[2])])
        self.assertEqual(c.port.baudrate,115200)
    def test_gates_and_invalid(self):
        for action in ("unsupported","moving","both","cancel"):
            c=Transport();cancel=Event()
            if action=="unsupported":c.support=False
            if action=="moving":c.safe=False
            if action=="cancel":cancel.set()
            with self.assertRaises(ValueError):c.change_transport(19200,0xe1 if action=="both" else 0xe0,cancel)
            self.assertEqual(c.writes,[])
