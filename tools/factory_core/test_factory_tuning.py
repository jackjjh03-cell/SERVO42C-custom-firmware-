import threading
import unittest
from factory_tuning import candidates,choose,run_trials,measure

class Fake:
    def __init__(self):
        self.saved=(1638,1,1638);self.gains=self.saved;self.active=False;self.enabled=False;self.moves=[]
        self.data={7:1,19:65535,24:0,25:0,26:0,34:0,35:1,36:1,37:1,39:0,4:1200,13:1200}
    def disabled(self):assert not self.enabled
    def identify(self):return 2
    def trial_supported(self):return True
    def report(self):
        data=[0]*45
        for i,v in self.data.items():data[i]=v
        for i,v in enumerate(self.gains,21):data[i]=v
        return data
    def query(self,i):return self.report()[i]
    def stage_trial_gains(self,gains):self.disabled();self.active=True;self.gains=gains
    def release_inhibit(self):self.enabled=True;return True
    def inhibit(self):self.enabled=False;self.active=False;self.gains=self.saved
    def trial_active(self):return self.active

def response(c,angle,cancel):
    c.moves.append(angle)
    return {"rms_error":abs(c.gains[0]-1800),"overshoot":0,"settle_s":.1,"rms_demand":50,"samples":20}

class Tuning(unittest.TestCase):
    def test_bounded_trials_and_rollback(self):
        c=Fake();r=run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(c.moves,[10,-10]*3)
        self.assertEqual(r["recommended"]["gains"],candidates(c.saved)[2])
        self.assertEqual(c.gains,c.saved);self.assertFalse(c.enabled or c.active)
    def test_fault_never_reverses_or_retries(self):
        c=Fake()
        def fail(c,angle,cancel):
            c.moves.append(angle);raise RuntimeError("fault")
        with self.assertRaises(RuntimeError):run_trials(c,"Precision",threading.Event(),fail)
        self.assertEqual(c.moves,[10]);self.assertEqual(c.gains,c.saved);self.assertFalse(c.enabled)
    def test_cancel_no_additional_motion(self):
        c=Fake();cancel=threading.Event()
        def stop(c,angle,event):
            r=response(c,angle,event);event.set();return r
        with self.assertRaises(RuntimeError):run_trials(c,"Speed",cancel,stop)
        self.assertEqual(c.moves,[10]);self.assertFalse(c.enabled or c.active)
    def test_invalid_baseline(self):
        c=Fake();c.data[35]=0
        with self.assertRaises(ValueError):run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(c.moves,[])
if __name__=="__main__":unittest.main()
