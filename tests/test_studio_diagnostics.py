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
    def test_stop_on_transport_failure(self):
        c=Fake(True);report=diagnostics.collect(c)
        self.assertEqual(c.calls[-1],p.GET_DRIVE)
        self.assertIn("Further reads stopped",report)
        self.assertIn("Connection uncertain",report)

if __name__=="__main__":unittest.main()
