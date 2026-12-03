import unittest
import threading
from factory_studio import FactoryClient,packet,parse_reply,report_text,FIELDS,configuration_values,system_values,profile_text,parse_profile,signed_delta48
from export_application import encode,decode,LIMIT

class Fake(FactoryClient):
    def __init__(self):
        self.data=[0]*len(FIELDS);self.data[0]=2;self.data[2]=0xe0;self.data[3]=16;self.address=0xe0
        self.writes=[]
    def exchange(self,op,args,n):
        if op==0x8d:return self.data[args[0]] if args[0]<len(self.data) else 0xffffffff
        if op==0x3a:return 2 if self.data[24]==0 else 1
        self.writes.append((op,args))
        if op==0xf3:self.data[24]=0;self.data[31]=args[0]
        if op==0xf7:self.data[25]=0
        if op==0x85:self.data[6]=args[0]
        if op==0x87:self.data[9]=args[0]
        if op==0x83:self.data[4]=args[0]*200
        if op==0x84:self.data[3]=args[0] or 256
        if op==0xa1:self.data[21]=(args[0]<<8)|args[1]
        return 1

class Test(unittest.TestCase):
    def test_encoder_read_cancels_between_native_queries(self):
        class Encoder(Fake):
            def __init__(self):
                super().__init__()
                self.data[35]=self.data[36]=self.data[37]=1
                self.reads=[]
            def exchange(self,op,args,n):
                self.reads.append((op,args))
                if op==0x30:return 123456
                return super().exchange(op,args,n)
        for cut in range(6):
            c=Encoder()
            def check():
                if len(c.reads)>=cut:raise InterruptedError("Cancelled")
            with self.assertRaises(InterruptedError):c.encoder_sample_checked(2,check)
            self.assertEqual(len(c.reads),cut)
            self.assertEqual(c.writes,[])
        c=Encoder()
        self.assertEqual(c.encoder_sample(2)[1],123456)
        self.assertEqual(len(c.reads),5)
        self.assertIsNone(c.encoder_sample(0))
        self.assertEqual(len(c.reads),5)
    def test_packet(self):
        self.assertEqual(packet(0xe0,0x8d,21),bytes.fromhex("e0 8d 15 82"))
        self.assertEqual(parse_reply(bytes.fromhex("e0 00 00 06 66 4c"),0xe0,4),1638)
        with self.assertRaises(IOError):parse_reply(b"\xe0\x00\x00",0xe0,4)
    def test_disabled_write(self):
        c=Fake();self.assertEqual(c.write_setting("EN (0=L, 1=H, 2=Hold)",2),2)
        self.assertEqual(c.writes,[(0x85,[2])])
        self.assertEqual(c.write_setting("Microsteps (1–256)",256),256)
        self.assertEqual(c.write_tuning("Kp raw",1638),1638)
        self.assertEqual(c.write_setting("Current index (0–12)",2),400)
        self.assertIn("Enable mode: Hold",report_text(c.report()))
    def test_display_sleep_and_strict_write_types(self):
        c=Fake()
        name="Display sleep (0=off, 1=on)"
        self.assertEqual(c.write_setting(name,1),1)
        self.assertEqual(c.writes,[(0x87,[1])])
        self.assertEqual(system_values(c.data)[name],1)
        for invalid in (True,1.0,-1,2,"1"):
            with self.assertRaises(ValueError):c.write_setting(name,invalid)
        self.assertEqual(c.writes,[(0x87,[1])])
    def test_stop_disable(self):
        c=Fake();c.data[24]=1;c.data[25]=1;c.data[31]=1
        c.stop_disable();self.assertEqual(c.writes,[(0xf3,[0]),(0xf7,[])])
        c=Fake();c.data[0]=1
        with self.assertRaises(ValueError):c.stop_disable()
        self.assertEqual(c.writes,[])
    def test_interlocks(self):
        for i,v in ((0,1),(24,1),(25,1),(31,1)):
            c=Fake();c.data[i]=v
            with self.assertRaises(ValueError):c.write_setting("EN (0=L, 1=H, 2=Hold)",2)
            self.assertEqual(c.writes,[])
    def test_identification(self):
        c=Fake();self.assertEqual(c.identify(),2)
        self.assertEqual(c.interface,"legacy R02 (unversioned)")
        class Versioned(Fake):
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return self.abi
                return super().exchange(op,args,n)
        v=Versioned();v.abi=0x00010001
        self.assertEqual(v.identify(),2);self.assertEqual(v.interface,"factory-core ABI 1")
        v.abi=0x00020001
        self.assertEqual(v.identify(),2)
        self.assertFalse(v.guarded_supported())
        self.assertEqual(v.writes,[])
        c.data[2]=0xe1
        with self.assertRaises(IOError):c.identify()
        self.assertEqual(c.writes,[])
    def test_abi2_guarded_mode(self):
        class V2(Fake):
            def __init__(self):
                super().__init__()
                self.data[19]=65535;self.inhibited=False
                self.data[24]=1;self.data[31]=1
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return 0x00010002
                if op==0x8d and args==[0xfc]:return int(self.inhibited)
                if op==0x8e:
                    self.writes.append((op,args))
                    v=args[0]
                    if v==0:
                        self.inhibited=True
                        for i in (24,25,31):self.data[i]=0
                    elif v in (1,2,3) and self.inhibited:self.data[0]=v-1
                    elif v==4 and self.inhibited:self.inhibited=False;self.data[24]=1
                    else:return 0
                    return 1
                return super().exchange(op,args,n)
        c=V2()
        with self.assertRaises(ValueError):c.select_mode(1)
        self.assertEqual(c.writes,[])
        c.stop_disable()
        self.assertTrue(c.pc_inhibited())
        c.select_mode(1)
        self.assertEqual(c.data[24],0)
        self.assertEqual(c.data[0],1)
        self.assertEqual(c.write_setting("Current index (0–12)",3),600)
        self.assertTrue(c.release_inhibit())
        self.assertEqual(c.writes,[(0x8e,[0]),(0x8e,[2]),(0x83,[3]),(0x8e,[4])])
        c.inhibit();c.data[19]=4
        before=list(c.writes)
        with self.assertRaises(ValueError):c.select_mode(2)
        self.assertEqual(c.writes,before)
    def test_guarded_idle_uart_requires_inhibit_even_if_drive_is_off(self):
        class Guarded(Fake):
            def __init__(self):
                super().__init__();self.inhibited=False;self.gates=0
            def exchange(self,op,args,n):
                if op==0x8d:
                    if args==[0xfe]:return 0x4f533432
                    if args==[0xfd]:return 0x00010004
                    if args==[0xfc]:return int(self.inhibited)
                    if args==[0xf6]:return self.gates
                return super().exchange(op,args,n)
        c=Guarded();c.rework=True
        with self.assertRaisesRegex(ValueError,"Assert PC output inhibit"):c.write_setting("Current index (0–12)",3)
        self.assertEqual(c.writes,[])
        c.inhibited=True;c.gates=3
        with self.assertRaisesRegex(ValueError,"gate shutdown"):c.write_setting("Current index (0–12)",3)
        self.assertEqual(c.writes,[])
        c.gates=0
        self.assertEqual(c.write_setting("Current index (0–12)",3),600)
    def test_known_native_disable_is_first_request(self):
        class Known(Fake):
            abi=0x10004
            def __init__(self):
                super().__init__();self.requests=[];self.data[24]=1
            def exchange(self,op,args,n):
                self.requests.append((op,args))
                if op==0x8e and args==[0]:
                    self.data[24]=0;return 1
                if op==0x8d and args==[0xfc]:return 1
                if op==0x8d and args[0] in (0xfe,0xfd):raise IOError("identity unavailable")
                return super().exchange(op,args,n)
        c=Known();c.stop_disable()
        self.assertEqual(c.requests,[(0x8e,[0]),(0x8d,[0xfc]),(0x8d,[24]),(0x3a,[])])
    def test_native_enable_and_inhibit_gate_confirmation(self):
        class Native(Fake):
            def __init__(self):
                super().__init__()
                self.rework=True;self.inhibited=True;self.gates=0
                self.enable_gates=3;self.stop_gates=0;self.stop_motion=0
                self.storage=0;self.cal_state=0;self.signature=0x52303232
            def exchange(self,op,args,n):
                if op==0x8d:
                    values={0xfe:0x4f533432,0xfd:0x10004,0xed:self.signature,
                            0xfc:int(self.inhibited),0xf2:self.storage,
                            0xf3:0,0xf1:self.cal_state,0xf6:self.gates}
                    if args[0] in values:return values[args[0]]
                if op==0x8e:
                    self.writes.append((op,args))
                    self.inhibited=args==[0]
                    self.data[24]=int(not self.inhibited)
                    self.data[25]=self.stop_motion if self.inhibited else 0
                    self.gates=self.stop_gates if self.inhibited else self.enable_gates
                    return 1
                return super().exchange(op,args,n)
        for field,value in (("gates",1),("storage",1),("cal_state",2),
                            ("cal_state",5),("signature",0xffffffff)):
            c=Native();setattr(c,field,value)
            with self.assertRaises(ValueError):c.release_inhibit()
            self.assertEqual(c.writes,[])
        c=Native();c.enable_gates=1
        with self.assertRaisesRegex(IOError,"enabled PWM gates"):c.release_inhibit()
        self.assertEqual(c.writes,[(0x8e,[4])])
        c=Native();self.assertTrue(c.release_inhibit());c.inhibit()
        self.assertEqual(c.writes,[(0x8e,[4]),(0x8e,[0])])
        for field,value in (("stop_gates",1),("stop_motion",2)):
            c=Native();c.release_inhibit();setattr(c,field,value)
            with self.assertRaisesRegex(IOError,"shutdown or motion stop"):c.inhibit()
            self.assertEqual(c.writes,[(0x8e,[4]),(0x8e,[0])])
    def test_uart_hold_requires_explicit_protection_and_verified_disabled_state(self):
        class Native(Fake):
            def __init__(self):
                super().__init__()
                self.events=[]
                self.cancel=None
            def disabled(self):
                self.events.append("disabled")
                if self.data[24] or self.data[25]:raise ValueError("not disabled")
            def write_setting(self,name,value):
                self.events.append((name,value));self.data[7]=value
                if self.cancel:self.cancel.set()
                return value
            def release_inhibit(self,cancel=None):
                self.events.append("enable")
                return True
        c=Native()
        with self.assertRaisesRegex(ValueError,"Protection"):c.prepare_protected_uart_enable()
        self.assertEqual(c.events,["disabled"])
        c=Native()
        self.assertTrue(c.prepare_protected_uart_enable(True))
        self.assertEqual(c.events,["disabled",("Protection (1=on)",1),"disabled","enable"])
        c=Native();c.data[7]=1
        self.assertTrue(c.prepare_protected_uart_enable())
        self.assertEqual(c.events,["disabled","disabled","enable"])
        c=Native();c.data[0]=1
        with self.assertRaises(ValueError):c.prepare_protected_uart_enable(True)
        self.assertEqual(c.events,["disabled"])
        c=Native();c.data[24]=1
        with self.assertRaises(ValueError):c.prepare_protected_uart_enable(True)
        self.assertEqual(c.events,["disabled"])
        c=Native();c.cancel=threading.Event()
        with self.assertRaisesRegex(ValueError,"cancelled"):c.prepare_protected_uart_enable(True,c.cancel)
        self.assertNotIn("enable",c.events)

    def test_old_abi_cannot_select_or_enable(self):
        c=Fake()
        for fn in (lambda:c.select_mode(1),c.release_inhibit,c.inhibit):
            with self.assertRaises(ValueError):fn()
        self.assertEqual(c.writes,[])
    def test_abi3_finite_move(self):
        class V3(Fake):
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return 0x00010003
                if op==0x8d and args==[0xfc]:return 0
                if op==0x8d and args==[0xfb]:return 1
                return super().exchange(op,args,n)
        c=V3()
        for i,v in {7:1,11:25,19:65535,24:1,31:1,35:1,36:1,37:1}.items():c.data[i]=v
        self.assertEqual(c.start_increment(90,1),800)
        self.assertEqual(c.writes,[(0xfd,[0x81,0,0,3,32])])
        cancel=threading.Event();cancel.set()
        with self.assertRaises(ValueError):c.start_increment(90,1,cancel=cancel)
        self.assertEqual(len(c.writes),1)
        for i in (24,35,36,37):
            c.data[i]=0
            with self.assertRaises(ValueError):c.start_increment(90,1)
            c.data[i]=1
        c.data[25]=2
        with self.assertRaises(ValueError):c.start_increment(90,1)
        self.assertEqual(len(c.writes),1)
        c.data[25]=0
        with self.assertRaisesRegex(ValueError,"geometry changed"):
            c.start_increment(90,1,expected_geometry=(50,16))
        self.assertEqual(len(c.writes),1)
        self.assertEqual(c.start_increment(90,1,expected_geometry=(25,16)),800)
    def test_configuration_batch_and_profiles(self):
        c=Fake();c.data[7]=1
        baseline=configuration_values(c.report())
        draft=dict(baseline);draft["Current index (0–12)"]=3
        self.assertEqual(parse_profile(profile_text(draft)),draft)
        self.assertEqual(c.apply_configuration(draft,baseline)[0],1)
        self.assertEqual(c.writes,[(0x83,[3])])
        with self.assertRaises(ValueError):c.apply_configuration(draft,baseline)
        self.assertEqual(len(c.writes),1)
        invalid=dict(draft);invalid["Protection (1=on)"]=0
        with self.assertRaises(ValueError):profile_text(invalid)
        with self.assertRaises(ValueError):parse_profile('{"schema":"wrong","settings":{}}')
    def test_system_settings_do_not_write_mode_specific_values(self):
        c=Fake();c.data[4]=123;c.data[7]=0;c.data[21]=65535
        baseline=system_values(c.data);draft=dict(baseline)
        draft["EN (0=L, 1=H, 2=Hold)"]=2
        self.assertEqual(c.apply_system_settings(draft,baseline),draft)
        self.assertEqual(c.writes,[(0x85,[2])])
        self.assertEqual(c.data[4],123);self.assertEqual(c.data[21],65535);self.assertEqual(c.data[7],0)
        with self.assertRaises(ValueError):c.apply_system_settings(draft,baseline)
        c.data[7]=1;baseline=system_values(c.data);draft=dict(baseline);draft["Protection (1=on)"]=0
        with self.assertRaises(ValueError):c.apply_system_settings(draft,baseline)
        self.assertEqual(c.writes,[(0x85,[2])])
    def test_system_batch_external_change_and_cancellation(self):
        class Change(Fake):
            def write_setting(self,name,value):
                result=super().write_setting(name,value)
                self.data[5]=1
                return result
        c=Change();c.data[7]=1
        base=system_values(c.data);draft=dict(base)
        draft["Microsteps (1–256)"]=32
        draft["EN (0=L, 1=H, 2=Hold)"]=2
        with self.assertRaisesRegex(IOError,"Verified before failure: Microsteps"):
            c.apply_system_settings(draft,base)
        self.assertEqual(c.writes,[(0x84,[32])])
        self.assertEqual(c.data[6],0)
        c=Fake();c.data[7]=1;base=system_values(c.data);draft=dict(base)
        draft["Microsteps (1–256)"]=32
        cancel=threading.Event();original=c.query
        def interrupted(i):
            value=original(i)
            if i==3:cancel.set()
            return value
        c.query=interrupted
        with self.assertRaisesRegex(ValueError,"cancelled"):
            c.apply_system_settings(draft,base,cancel)
        self.assertEqual(c.writes,[])
    def test_configuration_cancel_between_writes(self):
        cancel=threading.Event()
        class Cancelling(Fake):
            def write_setting(self,name,value):
                result=super().write_setting(name,value)
                cancel.set()
                return result
        c=Cancelling();c.data[7]=1
        baseline=configuration_values(c.report())
        draft=dict(baseline);draft["Current index (0–12)"]=3;draft["Microsteps (1–256)"]=32
        with self.assertRaisesRegex(IOError,"cancelled between writes"):
            c.apply_configuration(draft,baseline,cancel)
        self.assertEqual(c.writes,[(0x83,[3])])
        with self.assertRaisesRegex(ValueError,"cancelled before transmission"):
            c.apply_configuration(draft,baseline,cancel)
        self.assertEqual(len(c.writes),1)
    def test_encoder_delta_wrap(self):
        self.assertEqual(signed_delta48(3,(1<<48)-2),5)
        self.assertEqual(signed_delta48((1<<48)-2,3),-5)
        self.assertEqual(signed_delta48(100,110),-10)
        c=Fake()
        self.assertIsNone(c.encoder_sample(0))
        self.assertIsNone(c.encoder_sample(1))
        self.assertEqual(c.writes,[])
        class Encoder(Fake):
            def exchange(self,op,args,n):
                if op==0x30:
                    assert n==6
                    return (1<<48)-1
                return super().exchange(op,args,n)
        c=Encoder()
        for i in (35,36,37):c.data[i]=1
        self.assertEqual(c.encoder_sample(2)[1],(1<<48)-1)
    def test_experimental_profile_readback(self):
        class V4(Fake):
            def __init__(self):
                super().__init__();self.profile=0;self.asymmetric=False
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return 0x00010004
                if op==0x8d and args==[0xfb]:return 1
                if op==0x8d and args==[0xfc]:return 0
                if op==0x8d and args==[0xec]:return 0x41535931 if self.asymmetric else 0xffffffff
                if op==0x8d and args==[0xf9]:return self.profile
                if op==0xa6:
                    self.writes.append((op,args));self.profile=(args[0]<<8)|args[1];return 1
                return super().exchange(op,args,n)
        c=V4()
        for i,v in {7:1,11:25,19:65535,24:1,31:1,35:1,36:1,37:1}.items():c.data[i]=v
        self.assertEqual(c.start_increment(90,1,(2,6)),800)
        self.assertEqual(c.writes,[(0xa6,[2,6]),(0xfd,[0x81,0,0,3,32])])
        self.assertEqual(c.profile_config(),(2,6))
        c.data[25]=2
        with self.assertRaises(ValueError):c.configure_profile(1,4)
        self.assertEqual(len(c.writes),2)
        with self.assertRaises(ValueError):c.configure_profile(1,13)
        self.assertEqual(len(c.writes),2)
        c.data[25]=0
        with self.assertRaisesRegex(ValueError,"independent ramps"):c.start_increment(90,5,(130,0x24))
        self.assertEqual(len(c.writes),2)
        c.asymmetric=True
        self.assertEqual(c.start_increment(-90,5,(130,0x24)),800)
        self.assertEqual(c.writes[-2:],[(0xa6,[130,0x24]),(0xfd,[5,0,0,3,32])])
        self.assertEqual(c.profile_config(),(130,0x24))
        c.data[25]=2
        with self.assertRaises(ValueError):c.configure_profile(129,0x42)
        self.assertEqual(len(c.writes),4)
        with self.assertRaises(ValueError):c.configure_profile(129,0xd2)
        self.assertEqual(len(c.writes),4)
    def test_experimental_limits(self):
        class V5(Fake):
            def __init__(self):
                super().__init__();self.flags=0;self.low=0;self.high=0;self.obs=0;self.pos=100
                self.data[24]=0;self.data[25]=0;self.data[35]=self.data[36]=self.data[37]=1
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return 0x00010005
                if op==0x8d and args==[0xfc]:return 1
                if op==0x8d and args==[0xfb]:return 1
                if op==0x8d and args==[0xf8]:return self.flags
                if op==0x8d and args==[0xf7]:return self.low
                if op==0x8d and args==[0xf6]:return self.high
                if op==0x8d and args==[0xf5]:self.obs+=1;return self.obs
                if op==0x30:return self.pos
                if op==0x8e:
                    self.writes.append((op,args))
                    if args==[5]:self.low=self.pos;self.flags=1
                    if args==[6]:self.high=self.pos;self.flags=3
                    if args==[7]:self.flags=7
                    if args==[8]:self.flags=0
                    return 1
                return super().exchange(op,args,n)
        c=V5();self.assertEqual(c.limit_action(5)[0],1)
        c.pos=200;self.assertEqual(c.limit_action(6)[0],3)
        c.pos=150;self.assertEqual(c.limit_action(7)[0],7)
        self.assertEqual(c.limit_action(8)[0],0)
        self.assertEqual(c.writes,[(0x8e,[5]),(0x8e,[6]),(0x8e,[7]),(0x8e,[8])])
        c.data[24]=1
        with self.assertRaises(ValueError):c.limit_action(5)
        self.assertEqual(len(c.writes),4)
    def test_stall_ack_never_enables(self):
        class Fault(Fake):
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return 0x00010004
                if op==0x8d and args==[0xfc]:return 1
                if op==0x3d:self.writes.append((op,args));self.data[26]=0;return 1
                return super().exchange(op,args,n)
        c=Fault();c.data[26]=1;c.data[24]=1
        with self.assertRaises(ValueError):c.acknowledge_stall()
        c.data[24]=0;c.acknowledge_stall()
        self.assertEqual(c.writes,[(0x3d,[])])
        c.acknowledge_stall()
        self.assertEqual(len(c.writes),1)
        cancel=threading.Event();cancel.set()
        with self.assertRaises(ValueError):c.release_inhibit(cancel)
        self.assertEqual(len(c.writes),1)
    def test_echo_discovery_and_nondefault_address(self):
        class Port:
            timeout=.5
            def __init__(self,echo):self.echo=echo;self.buffer=b"";self.writes=[]
            def reset_input_buffer(self):self.buffer=b""
            def write(self,frame):
                self.writes.append(frame)
                value={0xfe:0x4f533432,0xfd:0x10004,0:1,2:0xe4}[frame[2]]
                body=bytes((0xe4,))+value.to_bytes(4,"big")
                self.buffer=(frame if self.echo else b"")+body+bytes((sum(body)&255,))
                return len(frame)
            def flush(self):raise AssertionError("Do not wait on an unbounded driver flush")
            def read(self,n):
                data,self.buffer=self.buffer[:n],self.buffer[n:]
                return data
        for echo in (True,False):
            p=Port(echo);c=FactoryClient(p,address=0xe4,echo=None)
            self.assertEqual(c.identify(),1)
            self.assertEqual(c.abi,0x10004)
            self.assertIs(c.echo,echo)
            self.assertEqual(len(p.writes),4)
            self.assertTrue(all(frame[0]==0xe4 and frame[1]==0x8d for frame in p.writes))
    def test_native_slow_write_timeout_not_retried(self):
        class Port:
            timeout=.5
            def __init__(self):self.writes=[];self.timeouts=[];self.reply=bytes.fromhex("e0 01 e1")
            def reset_input_buffer(self):pass
            def write(self,data):self.writes.append(data);return len(data)
            def flush(self):raise AssertionError("Do not wait on an unbounded driver flush")
            def read(self,n):self.timeouts.append(self.timeout);return self.reply
        p=Port();c=FactoryClient(p)
        self.assertEqual(c.exchange(0x8e,[2],1),1)
        self.assertEqual(p.timeouts,[3]);self.assertEqual(p.timeout,.5)
        p.reply=b''
        with self.assertRaises(IOError):c.exchange(0x83,[1],1)
        self.assertEqual(len(p.writes),2);self.assertEqual(p.timeout,.5)
        self.assertIn("TX attempted E0 8E 02 70",c.traffic_text())
        self.assertIn("RX E0 01 E1",c.traffic_text())
        self.assertIn("ERROR",c.traffic_text())
        self.assertIn("Expected 3 reply bytes, received 0",c.traffic_text())
        self.assertEqual(c.traffic_text().count("TX attempted"),2)
    def test_calibration_failure_prevents_enable(self):
        class Fault(Fake):
            def exchange(self,op,args,n):
                if op==0x8d and args==[0xfe]:return 0x4f533432
                if op==0x8d and args==[0xfd]:return 0x00010004
                if op==0x8d and args==[0xfc]:return 1
                if op==0x8d and args==[0xf3]:return 1
                return super().exchange(op,args,n)
        c=Fault()
        with self.assertRaisesRegex(ValueError,"Calibration sweep failed"):c.release_inhibit()
        self.assertEqual(c.writes,[])
    def test_hex(self):
        b=bytes((i&255 for i in range(LIMIT)));h=encode(b)
        self.assertEqual(decode(h),b)
        with self.assertRaises(ValueError):decode(h.replace(":00000001FF",":00000001FE"))
        with self.assertRaises(ValueError):encode(b+b"\x00")
if __name__=="__main__":unittest.main()
