import unittest
from studio import diagnostics, protocol as p
from studio.client import DeviceRejected, LinkError

class Fake:
    def __init__(self,fail=False):self.calls=[];self.fail=fail
    def read(self,op):
        self.calls.append(op)
        if op==p.GET_RUN:raise DeviceRejected(op,3)
        if op==p.GET_DRIVE and self.fail:raise LinkError("timeout")
        if op==p.GET_BENCH:return (0,)*17+(14,)
        fields=next(fields for _,code,fields in diagnostics.READS if code==op)
        return (0,)*len(fields)

class DiagnosticsTests(unittest.TestCase):
    def test_read_only_report(self):
        c=Fake();report=diagnostics.collect(c)
        self.assertEqual(c.calls,[code for _,code,_ in diagnostics.READS]+[p.GET_BENCH])
        self.assertIn("raw_valid=True",report)
        self.assertIn("calibrated_valid=False",report)
        self.assertIn("EN_pin_high=True",report)
        self.assertIn("unsupported",report)
        self.assertIn("phase_current_raw=0",report)
        self.assertIn("Calibration readiness (firmware):",report)
        self.assertIn("ADC continuity:",report)
        self.assertIn("Acquisition registers:",report)
        self.assertIn('First failure: None captured',report)
    def test_bringup_report(self):
        class Bringup(Fake):
            def read(self,op):
                if op==p.HELLO:return (0,1,2,p.CAP_DIAGNOSTIC_ONLY)
                if op==p.GET_ADC_STATS:return (100,1,2,3,700,1330,0,4095,0,4095)
                if op==p.GET_INHIBIT_REGS:return (0,0,1200,1200,1200,1200,0,0)
                return super().read(op)
        report=diagnostics.collect(Bringup())
        self.assertIn("BRINGUP (diagnostic only)",report)
        self.assertIn("slot1_rail_samples=2",report)
        self.assertIn("both gates clear, compares inactive",report)
    def test_passive_fast_benchmark(self):
        class Fast(Fake):
            def read(self,op):
                if op==p.GET_FAST_BENCH:return (1000,2400,19999,19999,19999,1800,0,0,1234)
                return super().read(op)
        report=diagnostics.collect(Fast())
        self.assertIn("19999 ADC IRQ/s",report)
        self.assertIn("peak 1800 / 2400 cycles",report)
        self.assertIn("not energized FOC qualification",report)
    def test_bench_capture(self):
        class Bench(Fake):
            def read(self,op):
                if op==p.HELLO:return (0,1,2,p.CAP_DIAGNOSTIC_ONLY)
                return super().read(op)
        now=[0.]
        def sleep(seconds):now[0]+=seconds
        c=Bench()
        rows,error=diagnostics.capture_bench(c,0.3,0.1,lambda:now[0],sleep)
        self.assertIsNone(error)
        self.assertEqual(len(rows),3)
        self.assertEqual(len(rows[0]),len(diagnostics.BENCH_CSV_FIELDS))
        self.assertEqual(c.calls,[p.GET_BENCH]*3)
        with self.assertRaises(ValueError):diagnostics.capture_bench(Fake())
    def test_bench_anomaly_report(self):
        class Bench(Fake):
            def read(self,op):
                if op==p.GET_BENCH_EVENT:return (24,123,5,1330,4095,0,122)
                return super().read(op)
        self.assertIn("slot1 at rail, slot2 at rail",diagnostics.collect(Bench()))
    def test_bench_findings(self):
        b=dict(zip(p.BENCH_FIELDS,(0,)*18))
        self.assertEqual(diagnostics.bench_findings(b),[])
        b.update(adc_samples=2,flags=8,scale=700,slot1=4095,slot2=2048)
        findings=diagnostics.bench_findings(b,(2,1,1,0,0,0,0,0,0,0),(4096,0,1200,1200,1200,1200,0,0))
        self.assertIn("low ADC scale",findings)
        self.assertIn("current feedback at rail",findings)
        self.assertIn("PWM inhibit register mismatch",findings)
        self.assertIn(diagnostics.ISSUES_URL,diagnostics.TEST_GUIDE)
    def test_adc_rate(self):
        class Running(Fake):
            def read(self,op):
                if op==p.GET_BENCH:
                    self.calls.append(op)
                    second=self.calls.count(op)==2
                    values=[0]*18;values[0]=200 if second else 100;values[2]=2000 if second else 1000;values[-1]=10
                    return tuple(values)
                return super().read(op)
        self.assertIn("10000.0 samples/s",diagnostics.collect(Running()))
    def test_latched_failure_reason(self):
        class Failed(Fake):
            def read(self,op):
                if op==p.GET_FAILURE:return (7,100,32,5,1326,2048,2073,15974,1210,20,2450)
                return super().read(op)
        report=diagnostics.collect(Failed())
        self.assertIn('Sustained DMA completion backlog',report)
        self.assertIn('Wait ticks: 1210',report)
    def test_frozen_history_in_copy_report(self):
        class History(Fake):
            def read(self,op):
                if op==p.HELLO:return (0,1,31,p.CAP_DIAGNOSTIC_ONLY)
                if op==p.ADC_HISTORY:return (2,56,33)
                if op in (p.ADC_CAPTURE_REGS0,p.ADC_CAPTURE_REGS1):return tuple(range(11))
                return super().read(op)
            def request(self,op,payload):
                assert op==p.ADC_HISTORY_READ
                return p.ADC_HISTORY_ROW.pack(payload[0],100,5<<16,1321,4095,4095,1321,4095,4095,0,0)
        report=diagnostics.collect(History())
        self.assertIn("Frozen ADC history: count=2, reason_mask=56",report)
        self.assertIn("ADC[1]",report)
        self.assertIn("direct2=4095",report)
        self.assertIn("ADC_JQR=0x00000003",report)
    def test_stop_on_transport_failure(self):
        c=Fake(True);report=diagnostics.collect(c)
        self.assertEqual(c.calls[-1],p.GET_DRIVE)
        self.assertIn("Further reads stopped",report)
        self.assertIn("Connection uncertain",report)

if __name__=="__main__":unittest.main()
