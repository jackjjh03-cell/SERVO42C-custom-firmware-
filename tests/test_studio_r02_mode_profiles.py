import pathlib,tempfile,unittest
from threading import Event
from studio import r02_mode_profiles as m
from tools.factory_core.factory_studio import FIELDS,configuration_values

class Fake:
    def __init__(self):
        self.data=[0]*len(FIELDS)
        for i,v in {0:1,3:16,4:1200,7:1,8:1,13:1080,21:1638,22:1,23:1638}.items():self.data[i]=v
        self.calls=[]
    def disabled(self):self.calls.append("disabled")
    def report(self):return list(self.data)
    def select_mode(self,mode):self.calls.append(("mode",mode));self.data[0]=mode
    def apply_configuration(self,draft,baseline,cancel):
        assert configuration_values(self.data)==baseline
        self.calls.append(("apply",self.data[0],dict(draft)))
        self.data[21]=draft["Kp raw"]
class TestModes(unittest.TestCase):
    def test_capture_and_restore(self):
        c=Fake();original=m.capture(configuration_values(c.data))
        uart=dict(original);uart["Kp raw"]=2400
        with tempfile.TemporaryDirectory() as folder:
            path=pathlib.Path(folder)/"modes.json"
            p=m.switch(c,2,{"UART":uart},Event(),path)
            self.assertEqual(p["FOC"],original)
            self.assertEqual(m.load(path)["FOC"],original)
            self.assertEqual(c.data[21],2400)
            m.switch(c,1,p,Event(),path)
            self.assertEqual(c.data[21],1638)
            self.assertEqual(p["UART"]["Kp raw"],2400)
            self.assertEqual(c.data[3],16)
    def test_cancel_before_mode_write(self):
        c=Fake();cancel=Event();cancel.set()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):m.switch(c,2,{},cancel,pathlib.Path(folder)/"modes.json")
            self.assertEqual(c.data[0],1)
            self.assertEqual(c.calls,["disabled"])
