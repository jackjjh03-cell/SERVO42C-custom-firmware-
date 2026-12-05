import unittest
from threading import Event
from studio.absolute_motion import execute_absolute_move,uart_hold_state,uart_waiting_for_en
from studio.controller_native import MotionCancelled
from studio.core.factory_motion import plan_increment,nominal_encoder_delta

class Fake:
    def __init__(self):
        self.pos=0;self.packets=[];self.elapsed=0;self.stall=False;self.stuck=False;self.fail_last=False
    def identify(self):return 2
    def query(self,i):return {5:0,11:25,3:16}[i]
    def encoder_sample(self,mode):return (self.elapsed,self.pos)
    def start_increment(self,angle,speed,profile,cancel,expected_geometry=None,absolute=False):
        assert absolute and expected_geometry==(25,16)
        packet,count=plan_increment(angle,25,16,speed,absolute=True)
        signed=count if packet[0]&128 else -count
        self.packets.append(signed)
        if not self.stuck and not (self.fail_last and len(self.packets)==2):
            self.pos+=nominal_encoder_delta(signed,25,16)
        return count
    def snapshot(self,*args,**kwargs):
        return {"verified":True,"owner":1,"inhibit":0,"storage":0,"calibration":0,
                "extension":{"gates":3,"cal_state":0},"sample":(self.elapsed,self.pos),
                "data":{0:2,3:16,5:0,7:1,11:25,19:65535,24:1,25:0,26:int(self.stall),27:0,31:1,34:0,35:1,36:1,37:1,39:0}}
    def sleep(self,t):self.elapsed+=t

class AbsoluteTests(unittest.TestCase):
    def run_move(self,c,target,cancel=None,telemetry=None):
        return execute_absolute_move(c,target,0,0,3,(1,6),cancel or Event(),c.snapshot,
                                     telemetry=telemetry,clock=lambda:c.elapsed,sleep=c.sleep)
    def test_multi_turn_single_packet(self):
        for direction in (1,-1):
            c=Fake()
            result=self.run_move(c,direction*655360)
            self.assertEqual(result.pulses,32000)
            self.assertTrue(result.settled)
            self.assertEqual(c.packets,[direction*32000])
    def test_segmented_exact_count_and_sign(self):
        for direction in (1,-1):
            c=Fake()
            result=self.run_move(c,direction*65536*40)
            self.assertEqual(result.pulses,128000)
            self.assertTrue(result.settled)
            self.assertEqual(c.packets,[direction*102400,direction*25600])
    def test_fault_blocks_next_segment(self):
        c=Fake();c.stall=True
        with self.assertRaisesRegex(IOError,"state or reference"):
            self.run_move(c,65536*40)
        self.assertEqual(c.packets,[102400])
    def test_endpoint_failure_blocks_next_segment(self):
        c=Fake();c.stuck=True
        with self.assertRaisesRegex(IOError,"did not reach"):
            self.run_move(c,65536*40)
        self.assertEqual(c.packets,[102400])
    def test_final_endpoint_failure_is_reported_without_a_correction(self):
        for turns,packets in ((1,[3200]),(40,[102400,25600])):
            c=Fake();c.stuck=turns==1;c.fail_last=turns==40
            result=self.run_move(c,turns*65536)
            self.assertFalse(result.settled)
            self.assertEqual(result.pulses,sum(packets))
            self.assertEqual(c.packets,packets)
    def test_stop_during_final_endpoint_verification(self):
        c=Fake();cancel=Event()
        with self.assertRaises(MotionCancelled):
            self.run_move(c,65536,cancel,lambda *args:cancel.set())
        self.assertEqual(c.packets,[3200])
    def test_stop_blocks_next_segment(self):
        c=Fake();cancel=Event()
        with self.assertRaises(MotionCancelled):
            self.run_move(c,65536*40,cancel,lambda *args:cancel.set())
        self.assertEqual(c.packets,[102400])
    def test_hold_admission(self):
        c=Fake();r=c.snapshot()
        self.assertTrue(uart_hold_state(r,True))
        r["inhibit"]=1;r["data"][24]=r["data"][31]=0;r["extension"]["gates"]=0
        self.assertTrue(uart_hold_state(r,False))
        r["data"][7]=0
        self.assertFalse(uart_hold_state(r,False))
        self.assertTrue(uart_hold_state(r,False,False))
        r["data"][34]=1
        self.assertFalse(uart_hold_state(r,False,False))

    def test_armed_external_en_wait(self):
        r=Fake().snapshot()
        r["data"][6]=0;r["data"][24]=0;r["extension"]["gates"]=0
        self.assertTrue(uart_waiting_for_en(r))
        r["data"][6]=1
        self.assertTrue(uart_waiting_for_en(r))
        r["data"][6]=2
        self.assertFalse(uart_waiting_for_en(r))
        r["data"][6]=1;r["data"][25]=2
        self.assertFalse(uart_waiting_for_en(r))
        r["data"][25]=0;r["inhibit"]=1
        self.assertFalse(uart_waiting_for_en(r))
