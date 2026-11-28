import unittest
from unittest.mock import patch
from studio import commissioning as c, protocol as p
from studio.client import DeviceRejected

class Controller:
    def __init__(self,flags=130,faults=8):
        self.flags=flags;self.faults=faults;self.writes=[];self.physical=True;self.generation=0
    def status(self):
        return dict(state=3 if self.faults else 0,faults=self.faults,observed=self.faults)
    def run_status(self):return dict(flags=self.flags,pending_fault=0)
    def write(self,op,*args):
        self.writes.append((op,args))
        if op==p.SET_ENABLE_HOLD:
            self.flags=(self.flags&~66)|(64 if args[0] else 2 if self.physical else 0)
        elif op==p.SAVE_SETTINGS:
            assert not self.flags&3
            self.generation+=1
    def read(self,op):
        if op==p.GET_STORAGE:return (bool(self.generation),0,self.generation)
        raise AssertionError(op)

@patch('studio.commissioning.time.sleep',lambda _:None)
class CommissioningTests(unittest.TestCase):
    def test_save_with_physical_enable(self):
        d=Controller()
        self.assertEqual(c.save(d),1)
        self.assertEqual(d.writes,[(p.SET_ENABLE_HOLD,(1,)),(p.SAVE_SETTINGS,())])
        self.assertTrue(d.flags&64)
    def test_setup_then_release(self):
        d=Controller(faults=0)
        c.configure(d,p.SET_PID,4096,0,0,0,500)
        self.assertTrue(d.flags&64)
        c.release(d)
        self.assertEqual(d.flags&3,2)
        self.assertNotIn(p.ARM,[op for op,_ in d.writes])
    def test_physical_stop(self):
        d=Controller(flags=192);d.physical=False
        with self.assertRaises(ValueError):c.release(d)
        self.assertEqual(d.flags&3,0)
    def test_active_never_changes(self):
        d=Controller(flags=131)
        with self.assertRaises(ValueError):c.save(d)
        self.assertEqual(d.writes,[])
    def test_electrical_fault_never_saves(self):
        d=Controller(faults=24)
        with self.assertRaises(ValueError):c.save(d)
        self.assertNotIn(p.SAVE_SETTINGS,[op for op,_ in d.writes])
    def test_start_only_manages_inhibit(self):
        self.assertEqual(c.sweep_checks([("External enable",False,""),("Current feedback",False,"")],{"flags":64}),[("External enable",True,""),("Current feedback",False,"")])
