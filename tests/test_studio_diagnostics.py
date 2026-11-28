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
    def test_stop_on_transport_failure(self):
        c=Fake(True);report=diagnostics.collect(c)
        self.assertEqual(c.calls[-1],p.GET_DRIVE)
        self.assertIn("Further reads stopped",report)
        self.assertIn("Connection uncertain",report)

if __name__=="__main__":unittest.main()
