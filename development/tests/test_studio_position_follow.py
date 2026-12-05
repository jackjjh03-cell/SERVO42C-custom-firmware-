import unittest
from threading import Event
from unittest.mock import patch

from studio.core.factory_motion import MotionCancelled, nominal_encoder_delta, plan_increment
from studio.position_follow import MAX_CORRECTION, PositionFollow


def snapshot(pos, now=1.0, mode=2, rotating=0, direction=0, geometry=25, microsteps=16):
    enabled = int(mode == 2)
    return {
        "verified":True,"owner":1,"inhibit":1-enabled,"storage":0,"calibration":0,
        "extension":{"gates":3*enabled,"cal_state":0},"sample":(now,pos),"direction_capable":True,
        "data":{0:mode,3:microsteps,5:direction,7:1,11:geometry,19:65535,24:enabled,25:rotating,26:0,27:0,
                31:enabled,34:0,35:1,36:1,37:1,39:0},
    }


class FollowTests(unittest.TestCase):
    def test_offsets_and_wrap_preserve_motion_direction(self):
        anchor=(1<<48)-200
        for leader_direction,follower_direction,reverse,sign in ((0,0,False,1),(1,0,False,-1),(1,1,False,1),(0,0,True,-1)):
            with self.subTest(leader=leader_direction,follower=follower_direction,reverse=reverse):
                leader=snapshot(anchor,mode=1,direction=leader_direction)
                follower=snapshot(40000,direction=follower_direction)
                link=PositionFollow(leader,follower,reverse,1.0)
                self.assertIsNone(link.correction(leader,follower,1.0))
                next_leader=snapshot(600,mode=1,direction=leader_direction)
                self.assertEqual(link.correction(next_leader,follower,1.1).pulses,39*sign)

    def test_corrections_stay_bounded_at_both_geometries_and_all_microsteps(self):
        for geometry in (25,50):
            for microsteps in range(1,257):
                follower=snapshot(0,geometry=geometry,microsteps=microsteps)
                leader=snapshot(0,mode=1)
                link=PositionFollow(leader,follower,False,1.0)
                for pos in (8000,-8000):
                    move=link.correction(snapshot(pos,mode=1),follower,1.0)
                    result=nominal_encoder_delta(move.pulses,geometry,microsteps)
                    self.assertLessEqual(abs(result),MAX_CORRECTION)
                    self.assertGreater(result*pos,0)

    def test_following_waits_for_actual_motion_and_ends_on_lag_or_no_progress(self):
        leader=snapshot(0,mode=1);follower=snapshot(0)
        link=PositionFollow(leader,follower,False,1.0)
        move=link.correction(snapshot(2000,mode=1),follower,1.0)
        link.dispatched(move,1.0)
        self.assertIsNone(link.correction(snapshot(2000,mode=1),snapshot(200,rotating=2),1.1))
        self.assertIsNone(link.correction(snapshot(2000,mode=1),snapshot(0),1.5))
        actual=nominal_encoder_delta(move.pulses,25,16)
        self.assertIsNone(link.correction(snapshot(2000,mode=1),snapshot(actual,now=1.6),1.6))
        self.assertIsNone(link.correction(snapshot(2000,mode=1),snapshot(actual,now=1.6),1.77))
        move=link.correction(snapshot(2000,mode=1),snapshot(actual,now=1.78),1.78)
        self.assertIsNotNone(move)
        link.dispatched(move,1.78)
        with self.assertRaisesRegex(ValueError,"did not settle"):
            link.correction(snapshot(2000,now=5.0,mode=1),snapshot(actual,now=5.0),5.0)
        with self.assertRaisesRegex(ValueError,"lag exceeds"):
            link.correction(snapshot(20000,now=5.1,mode=1),snapshot(600,now=5.1),5.1)

    def test_stale_restart_fault_and_configuration_changes_end_following(self):
        leader=snapshot(0,mode=1);follower=snapshot(0)
        link=PositionFollow(leader,follower,False,1.0)
        with self.assertRaisesRegex(ValueError,"stale"):
            link.correction(leader,follower,2.0)
        for changed in (dict(leader,owner=0),dict(leader,storage=1),dict(leader,calibration=1)):
            with self.assertRaisesRegex(ValueError,"healthy calibration"):
                link.correction(changed,follower,1.0)
        for changed in (snapshot(0,mode=1,direction=1),dict(leader,display_origin=10)):
            with self.assertRaisesRegex(ValueError,"reference"):
                link.correction(changed,follower,1.0)
        with self.assertRaisesRegex(ValueError,"Unexpected follower motion"):
            link.correction(leader,snapshot(0,rotating=2),1.0)
        for error in (400,-400 & 0xffffffff,None):
            changed=snapshot(0);changed["data"][27]=error
            with self.assertRaisesRegex(ValueError,"outside tolerance"):
                link.correction(leader,changed,1.0)

    def test_transmission_has_freshness_deadline_and_expected_direction(self):
        leader=snapshot(0,mode=1);follower=snapshot(0)
        link=PositionFollow(leader,follower,False,1.0)
        move=link.correction(snapshot(800,mode=1),follower,1.0)
        sent=[]
        class Client:
            def start_increment(self,angle,speed,profile,cancel,expected_geometry,absolute,expected_direction):
                if cancel.is_set():raise MotionCancelled("cancelled before dispatch")
                args,n=plan_increment(angle,*expected_geometry,speed,absolute=absolute)
                sent.append((args,profile,expected_direction))
                return n
        event=Event()
        with patch("studio.position_follow.time.monotonic",return_value=1.9):
            link.send(Client(),move,(1,6),event)
            event.set()
            with self.assertRaises(MotionCancelled):link.send(Client(),move,(1,6),event)
        event.clear()
        with patch("studio.position_follow.time.monotonic",return_value=2.0):
            with self.assertRaises(MotionCancelled):link.send(Client(),move,(1,6),event)
        self.assertEqual(sent,[(bytes((129,0,0,0,39)),(1,6),0)])
