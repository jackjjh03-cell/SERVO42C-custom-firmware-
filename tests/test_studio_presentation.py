import unittest
from studio.presentation import drive_summary, metric_values, relative_target, mode_id, mode_selection, visible_motion_rows


class PresentationTests(unittest.TestCase):
    def test_mode_families(self):
        for mode in range(6):
            self.assertEqual(mode_id(*mode_selection(mode)),mode)
        self.assertEqual(mode_id("FOC"),0)
        self.assertEqual(mode_id("OPEN"),5)
        self.assertEqual(mode_id("UART","Torque"),4)
        self.assertEqual(visible_motion_rows(0),())
        self.assertEqual(visible_motion_rows(5),())
        self.assertIn(8,visible_motion_rows(1))
        self.assertNotIn(8,visible_motion_rows(2))
        with self.assertRaises(ValueError):mode_id("unknown")

    def test_pulse_conversion(self):
        self.assertIn("3,200",drive_summary("16","25","8"))
        self.assertIn("400.0000",drive_summary("16","25","8"))
        self.assertIn("6,400",drive_summary("16","50","8"))
        self.assertIn("800.0000",drive_summary("16","50","8"))
        self.assertIn("valid",drive_summary("0","25","8"))

    def test_dashboard(self):
        s=dict(actual=65536,target=131072,speed_counts_s=65536,load_permille=123)
        self.assertEqual(metric_values(s,"Millimeters","8"),("8.000 mm","16.000 mm","8.000 mm","60.0 rpm","12.3%"))

    def test_relative_target(self):
        s=dict(state=2,mode=1,faults=0,position_lost=0,speed_counts_s=0,actual=500,target=500)
        r={"flags":35}
        self.assertEqual(relative_target(s,r,-100),400)
        for patch in ({"mode":0},{"state":0},{"speed_counts_s":1},{"target":501},{"position_lost":1}):
            with self.assertRaises(ValueError):relative_target(dict(s,**patch),r,100)
        with self.assertRaises(ValueError):relative_target(s,{"flags":3},100)
        with self.assertRaises(ValueError):relative_target(s,r,2**31)
