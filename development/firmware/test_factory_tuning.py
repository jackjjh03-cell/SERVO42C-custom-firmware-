import threading
import unittest
from factory_tuning import candidates,choose,run_trials,run_session_trials,measure,expected_increment,delta48,tuning_context,read_fields

class Fake:
    def __init__(self):
        self.saved=(1638,1,1638);self.gains=self.saved;self.active=False;self.enabled=False;self.moves=[]
        self.data={0:2,3:16,11:25,7:1,19:65535,24:0,25:0,26:0,34:0,35:1,36:1,37:1,39:0,4:1200,13:1200}
    def disabled(self):assert not self.enabled
    def identify(self):return 2
    def trial_supported(self):return True
    def report(self):
        data=[0]*45
        for i,v in self.data.items():data[i]=v
        for i,v in enumerate(self.gains,21):data[i]=v
        return data
    def query(self,i):return self.report()[i]
    def encoder_sample(self,mode):return (0.,self.data.get(38,0)&((1<<48)-1))
    def stage_trial_gains(self,gains,cancel=None):self.disabled();self.active=True;self.gains=gains
    def release_inhibit(self,cancel=None):self.enabled=True;return True
    def inhibit(self):self.enabled=False;self.active=False;self.gains=self.saved
    def trial_active(self):return self.active

def response(c,angle,cancel):
    c.moves.append(angle)
    return {"rms_error":abs(c.gains[0]-1800),"overshoot":0,"settle_s":.1,"rms_demand":50,"samples":20}

class Tuning(unittest.TestCase):
    def test_bounded_trials_and_rollback(self):
        c=Fake();r=run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(len(candidates(c.saved)),7)
        self.assertEqual(c.moves,[10,-10]*9)
        self.assertEqual(r["recommended"]["gains"],(1842,1,1638))
        self.assertIn("confirmed",r["reason"])
        self.assertEqual(r["trials"][-1]["gains"],r["recommended"]["gains"])
        self.assertEqual(c.gains,c.saved);self.assertFalse(c.enabled or c.active)
        self.assertEqual(r["context"],tuning_context(c.report()))
    def test_quick_trials_bound_and_restore(self):
        c=Fake();r=run_trials(c,"Balanced",threading.Event(),response,depth="Quick")
        self.assertLessEqual(len(r["trials"]),5)
        self.assertTrue(all(t["gains"][1:]==c.saved[1:] for t in r["trials"]))
        self.assertEqual(r["recommended"]["gains"],(1842,1,1638))
        self.assertEqual(c.gains,c.saved)
        self.assertFalse(c.enabled or c.active)
        with self.assertRaises(ValueError):run_trials(c,"Balanced",threading.Event(),response,depth="invalid")
    def test_performance_never_stages_or_changes_gains(self):
        class NoStage(Fake):
            def stage_trial_gains(self,*args,**kwargs):raise AssertionError("No tuning writes during performance test")
        c=NoStage();r=run_session_trials(c,"Balanced",threading.Event(),response,depth="Performance")
        self.assertEqual(len(r["trials"]),3)
        self.assertEqual(c.moves,[10,-10]*3)
        self.assertFalse(c.enabled or c.active)
        self.assertEqual(c.gains,c.saved)
    def test_restore_prior_hold_only_on_success(self):
        class Held(Fake):
            def __init__(self):
                super().__init__();self.enabled=True
            def query(self,i):
                return int(self.enabled) if i in (24,31) else super().query(i)
            def pc_inhibited(self):return not self.enabled
            def exchange(self,op,args,n):return 1 if args==[0xfb] else 3 if self.enabled else 0
        c=Held();r=run_session_trials(c,"Balanced",threading.Event(),response,depth="Quick",restore_hold=True)
        self.assertTrue(r["restored_hold"]);self.assertTrue(c.enabled);self.assertEqual(c.gains,c.saved)
        c=Held();cancel=threading.Event()
        def fail(c,angle,event):
            result=response(c,angle,event);event.set();return result
        with self.assertRaises(RuntimeError):
            run_session_trials(c,"Balanced",cancel,fail,depth="Quick",restore_hold=True)
        self.assertEqual(c.moves,[10]);self.assertFalse(c.enabled or c.active);self.assertEqual(c.gains,c.saved)
    def test_independent_candidates_and_zero_terms(self):
        base=(1638,1,1638)
        for item in candidates(base)[1:]:
            self.assertEqual(sum(a!=b for a,b in zip(base,item)),1)
        self.assertEqual(candidates((1,0,0)),((1,0,0),(2,0,0)))
        self.assertEqual(candidates((65535,0,0))[-1],(57344,0,0))
    def test_worst_direction_and_repeat_guard(self):
        c=Fake()
        def unbalanced(c,angle,event):
            m=response(c,angle,event)
            if c.gains!=c.saved and angle<0:m["rms_error"]=500
            return m
        r=run_trials(c,"Balanced",threading.Event(),unbalanced)
        self.assertEqual(r["recommended"]["gains"],c.saved)
        self.assertEqual(len(r["trials"]),8)
        c=Fake()
        def changing(c,angle,event):
            m=response(c,angle,event)
            if c.gains==c.saved and len(c.moves)>14:m["rms_error"]=500
            return m
        r=run_trials(c,"Balanced",threading.Event(),changing)
        self.assertEqual(r["recommended"]["gains"],c.saved)
        self.assertIn("Baseline response changed",r["reason"])
    def test_return_drift_aborts(self):
        c=Fake()
        def drift(c,angle,event):
            m=response(c,angle,event)
            if angle<0:c.data[38]=500
            return m
        with self.assertRaisesRegex(RuntimeError,"starting position"):
            run_trials(c,"Balanced",threading.Event(),drift)
        self.assertEqual(c.moves,[10,-10]);self.assertFalse(c.enabled or c.active)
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
    def test_measured_response_and_rejection(self):
        class Sample:
            def __init__(self,mode):
                self.t=0.;self.started=False;self.mode=mode
            def clock(self):return self.t
            def sleep(self,seconds):self.t+=seconds
            def start_increment(self,angle,speed,profile,cancel):
                self.started=True;self.angle=angle
                count,self.target=expected_increment(angle,25,16)
                return count
            def encoder_sample(self,mode):
                # Wrap the full 48-bit accumulator, not the local feedback.
                base=(1<<48)-1000
                value=0 if not self.started else -2000 if self.mode=="wrong" else round(self.target*min(self.t/.14,1))
                return self.t,(base+value)&((1<<48)-1)
            def query(self,i):
                if i==25:return 2 if self.started and self.t<.14 else 0
                if i==24:return 1
                if i==26:return int(self.mode=="fault" and self.started)
                if i==38:raise AssertionError("Do not use the rebased local feedback coordinate")
                if i==11:return 25
                if i==3:return 16
                if i==32:return 4000 if self.mode=="demand" else 100
                if i==27:return 30
                return 1 if i in (35,36,37) else 0
        for angle in (10,-10):
            c=Sample("normal")
            m=measure(c,angle,threading.Event(),c.clock,c.sleep)
            self.assertEqual(m["rms_error"],30)
            self.assertGreater(m["samples"],5)
            self.assertEqual(len(m["trace"]),m["samples"])
            self.assertEqual(m["target"],expected_increment(angle,25,16)[1])
        for kind in ("fault","wrong","demand"):
            c=Sample(kind)
            with self.assertRaises(RuntimeError):measure(c,10,threading.Event(),c.clock,c.sleep)
    def test_native_scaling_and_reference_wrap(self):
        # Non-power-of-two microsteps: use the factory integer scale, not
        # ideal counts/revolution. Both motor geometries and signs.
        for geom in (25,50):
            for micro in (1,3,16,127,255,256):
                p,target=expected_increment(10,geom,micro)
                self.assertEqual(target,(p*((8192+micro//2)//micro)+geom//2)//geom)
                self.assertEqual(expected_increment(-10,geom,micro),(p,-target))
        self.assertEqual(delta48(10,(1<<48)-10),20)
        self.assertEqual(delta48((1<<48)-10,10),-20)
    def test_drift_before_reenable(self):
        class Drift(Fake):
            def __init__(self):super().__init__();self.enables=0
            def release_inhibit(self,cancel=None):self.enables+=1;return super().release_inhibit(cancel)
            def inhibit(self):
                super().inhibit()
                if self.moves:self.data[38]=500
        c=Drift()
        with self.assertRaisesRegex(RuntimeError,"drifted while released"):
            run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(c.enables,1)
        self.assertEqual(c.moves,[10,-10])
    def test_combined_candidate_is_measured_and_repeated(self):
        c=Fake()
        def response_multi(c,angle,event):
            c.moves.append(angle)
            return {"rms_error":abs(c.gains[0]-1842)+abs(c.gains[2]-1434),
                    "overshoot":0,"settle_s":.1,"rms_demand":50,"samples":20}
        r=run_trials(c,"Balanced",threading.Event(),response_multi)
        self.assertEqual(r["recommended"]["gains"],(1842,1,1434))
        self.assertEqual(c.moves,[10,-10]*10)
        self.assertEqual(r["trials"][-1]["gains"],r["recommended"]["gains"])
        self.assertEqual(c.gains,c.saved)
        self.assertFalse(c.enabled or c.active)
    def test_configuration_change_aborts_before_next_trial(self):
        c=Fake()
        def changed(c,angle,event):
            r=response(c,angle,event)
            if angle<0:c.data[3]=32
            return r
        with self.assertRaisesRegex(RuntimeError,"configuration changed"):
            run_trials(c,"Balanced",threading.Event(),changed)
        self.assertEqual(c.moves,[10,-10])
        self.assertEqual(c.gains,c.saved)
        self.assertFalse(c.enabled or c.active)
    def test_change_during_staging_prevents_enable(self):
        class Changed(Fake):
            def stage_trial_gains(self,gains,cancel=None):
                super().stage_trial_gains(gains,cancel);self.data[3]=32
            def release_inhibit(self,cancel=None):raise AssertionError("Must not enable")
        c=Changed()
        with self.assertRaisesRegex(RuntimeError,"configuration changed"):
            run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(c.moves,[])
        self.assertEqual(c.gains,c.saved)
        self.assertFalse(c.enabled or c.active)
    def test_drift_during_staging_prevents_enable(self):
        class Drift(Fake):
            def stage_trial_gains(self,gains,cancel=None):
                super().stage_trial_gains(gains,cancel);self.data[38]=500
            def release_inhibit(self,cancel=None):raise AssertionError("Must not enable")
        c=Drift()
        with self.assertRaisesRegex(RuntimeError,"drifted during gain staging"):
            run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(c.moves,[])
        self.assertEqual(c.gains,c.saved)
        self.assertFalse(c.enabled or c.active)
    def test_change_after_forward_prevents_reverse(self):
        c=Fake()
        def changed(c,angle,event):
            r=response(c,angle,event)
            c.data[3]=32
            return r
        with self.assertRaisesRegex(RuntimeError,"configuration changed"):
            run_trials(c,"Balanced",threading.Event(),changed)
        self.assertEqual(c.moves,[10])
        self.assertEqual(c.gains,c.saved)
        self.assertFalse(c.enabled or c.active)
    def test_cancel_configuration_read(self):
        c=Fake();cancel=threading.Event();reads=[];query=c.query
        def read(i):
            reads.append(i)
            if len(reads)==2:cancel.set()
            return query(i)
        c.query=read
        with self.assertRaisesRegex(RuntimeError,"cancelled"):
            read_fields(c,(0,3,4,5,6,7),cancel)
        self.assertEqual(reads,[0,3])
        self.assertEqual(c.moves,[])
    def test_context_missing_or_changed(self):
        c=Fake();before=tuning_context(c.report())
        c.data[3]=32
        self.assertNotEqual(before,tuning_context(c.report()))
        self.assertIsNone(tuning_context({0:2}))
    def test_invalid_baseline(self):
        c=Fake();c.data[35]=0
        with self.assertRaises(ValueError):run_trials(c,"Balanced",threading.Event(),response)
        self.assertEqual(c.moves,[])
if __name__=="__main__":unittest.main()
