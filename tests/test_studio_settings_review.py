import unittest
from studio.settings_review import SettingsReview

class SettingsReviewTests(unittest.TestCase):
    def test_previous_and_draft(self):
        r=SettingsReview();a=(4096,0,0,2,8000);b=(8192,0,0,2,8000)
        self.assertIn("not read",r.summary("PID",a))
        r.observe("PID",a);r.observe("PID",b);r.observe("PID",b)
        self.assertEqual(r.previous["PID"],a)
        self.assertEqual(r.summary("PID",b),"Matches last controller readback")
        self.assertEqual(r.summary("PID",a),"1 unapplied change")
        self.assertEqual(r.changes("PID",["Kp"],a),[("Kp",4096,8192,4096)])
        self.assertIn("invalid",r.summary("PID",[""]))
        r.clear();self.assertFalse(r.current);self.assertFalse(r.previous)
