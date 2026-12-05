#!/usr/bin/env python3
"""Factory-core R02 desktop commissioning companion. No automatic motion."""
import argparse
import time
import json
import csv
import threading
try:
    from .factory_tuning import PROFILES,run_trials
except ImportError:
    from factory_tuning import PROFILES,run_trials
from collections import deque
try:
    from .factory_motion import MotionCancelled, plan_increment, pulses_per_revolution
except ImportError:
    from factory_motion import MotionCancelled, plan_increment, pulses_per_revolution

SHARED_UART_SELECTOR = 0xce
SHARED_UART_SIGNATURE = 0x42555331


class SharedUARTFirmwareError(IOError):
    def __init__(self):
        super().__init__("This controller's firmware does not support Shared adapter mode. Use a dedicated adapter or install the matching shared-adapter firmware.")

FIELDS=("Control mode","UART baud","UART address","Microsteps","Current raw","Direction",
"Enable mode","Protection","Interpolation","Auto display sleep","Alternate microsteps","Motor geometry",
"Current-loop gain raw (factory Q11 / ACC)","PWM limit raw","Position error limit","Origin mode","Origin speed",
"Origin direction","Origin position","Saved motion","Acceleration index","Kp raw","Ki raw","Kd raw",
"Drive enabled","UART motion state","Stall","Position error","Pulse position","Target","UART speed",
"UART enable request","Control output","Encoder angle","Encoder status","LUT ready","Knot valid",
"LUT valid","Feedback position","Startup state","Stall fault","Protection","ADC feedback 1",
"ADC feedback 2","Phase index")

# R02 uses original menu indices, NOT custom-firmware raw counts.
# Only writes that do not change control mode, geometry or serial connection are offered.
# No enable, move, calibration, factory reset or saved-motion commands.
SETTINGS={
    "Current index (0–12)":(0x83,0,12,4,lambda x:x*200),
    "Microsteps (1–256)":(0x84,1,256,3,lambda x:x),
    "EN (0=L, 1=H, 2=Hold)":(0x85,0,2,6,lambda x:x),
    "Direction (0=CW, 1=CCW)":(0x86,0,1,5,lambda x:x),
    "Display sleep (0=off, 1=on)":(0x87,0,1,9,lambda x:x),
    "Protection (1=on)":(0x88,1,1,7,lambda x:x),
    "Interpolation (0=off, 1=on)":(0x89,0,1,8,lambda x:x),
}
TUNING={"Kp raw":(0xa1,21),"Ki raw":(0xa2,22),"Kd raw":(0xa3,23),
        "Current-loop gain raw (factory Q11 / ACC)":(0xa4,12),"PWM limit raw":(0xa5,13)}

def configuration_values(data):
    values={}
    for name,(_,lo,hi,field,expected) in SETTINGS.items():
        raw=data[field]
        values[name]=next((v for v in range(lo,hi+1) if expected(v)==raw),None)
    for name,(_,field) in TUNING.items():values[name]=data[field]
    return values

SYSTEM_SETTINGS=tuple(key for key in SETTINGS if key!="Current index (0–12)")

def system_values(data):
    result={}
    for key in SYSTEM_SETTINGS:
        _,lo,hi,field,expected=SETTINGS[key]
        raw=data[field]
        if key.startswith("Protection") and raw==0:result[key]=0
        else:result[key]=next((v for v in range(lo,hi+1) if expected(v)==raw),None)
    return result

def validate_system(values,baseline):
    if not isinstance(values,dict) or set(values)!=set(SYSTEM_SETTINGS) or baseline is None:
        raise ValueError("Read current system settings before applying")
    for key,value in values.items():
        lo,hi=SETTINGS[key][1:3]
        # Keep an already-disabled factory setting unchanged; do not permit
        # Studio to turn protection off or silently enable it during edits.
        if type(value) is int and key.startswith("Protection") and value==0 and baseline.get(key)==0:continue
        if type(value) is not int or not lo<=value<=hi:raise ValueError("Invalid value for "+key)
    return dict(values)

def validate_configuration(values):
    if not isinstance(values,dict) or set(values)!=(set(SETTINGS)|set(TUNING)):
        raise ValueError("Profile must contain exactly the factory settings")
    for name,value in values.items():
        lo,hi=SETTINGS[name][1:3] if name in SETTINGS else (0,1200 if TUNING[name][0]==0xa5 else 65535)
        if type(value) is not int or not lo<=value<=hi:
            raise ValueError("Invalid value for "+name)
    return dict(values)

def profile_text(values):
    return json.dumps({"schema":"OpenSERVO42C-factory-config-1","settings":validate_configuration(values)},indent=2)

def parse_profile(text):
    doc=json.loads(text)
    if not isinstance(doc,dict) or doc.get("schema")!="OpenSERVO42C-factory-config-1" or set(doc)!={"schema","settings"}:
        raise ValueError("Not a factory-core configuration profile")
    return validate_configuration(doc["settings"])

def signed_delta48(current,previous):
    return ((current-previous+(1<<47))%(1<<48))-(1<<47)

def packet(address,op,*args):
    b=bytes((address,op,*args))
    return b+bytes((sum(b)&255,))

def parse_reply(data,address,n):
    if len(data)!=n+2:
        raise IOError("Expected {} reply bytes, received {} ({})".format(n+2,len(data),data.hex(" ").upper() or "no bytes"))
    if data[0]!=address:
        raise IOError("Reply address 0x{:02X}, expected 0x{:02X}: {}".format(data[0],address,data.hex(" ").upper()))
    if (sum(data[:-1])&255)!=data[-1]:
        raise IOError("Reply checksum mismatch: "+data.hex(" ").upper())
    return int.from_bytes(data[1:-1],"big")

def motion_exchange(client,op,args,n,cancel):
    """Recheck motion admission after waiting for a shared serial port."""
    if getattr(client,"shared_endpoint",None) is None or cancel is None:
        return client.exchange(op,args,n)
    def check():
        if cancel.is_set():raise MotionCancelled("Motion cancelled before transmission")
    return client.exchange(op,args,n,before_send=check)

class FactoryClient:
    def __init__(self,port,address=0xe0,echo=False,shared_endpoint=None):
        self.port=port;self.address=address;self.echo=echo
        self.shared_endpoint=shared_endpoint
        self.serial_priority=2
        self._traffic=deque(maxlen=1500);self._important=deque(maxlen=250)
        self._traffic_lock=threading.Lock()
        self._next_request=0.0
    def _record(self,kind,frame,detail="",important=False):
        item=(time.monotonic(),kind,bytes(frame).hex(" ").upper(),detail)
        with self._traffic_lock:
            self._traffic.append(item)
            if important:self._important.append(item)
        # Studio owns a separate bounded history which survives reconnects.
        # Keep native frames distinct from the legacy framed protocol.
        log=getattr(self,"traffic",None)
        if log is not None:
            log.record("native" if important else "poll","NATIVE "+kind,
                       data=frame,note=detail,error=kind=="ERROR")
    def traffic_text(self,all_frames=False):
        with self._traffic_lock:
            rows=list(self._traffic if all_frames else self._important)
        return "\n".join("{:.3f} {} {} {}".format(*row).rstrip() for row in rows)
    def exchange(self,op,args,n,*,before_send=None):
        f=packet(self.address,op,*args)
        important=op not in (0x8d,0x30)
        # Native menu changes can include a 1.2 s OLED delay.
        slow=(op==0x8e and args and args[0] in (1,2,3)) or op in (0x83,0x84,0x85,0x86,0x87,0x88,0x89,0x8a,0x8b,0xa1,0xa2,0xa3,0xa4,0xa5)
        try:
            if self.shared_endpoint is not None:
                with self.shared_endpoint.transaction(self.serial_priority,slow) as port:
                    return self._exchange_frame(port,op,args,n,f,important,slow,before_send)
            delay=self._next_request-time.monotonic()
            if delay>0:time.sleep(delay)
            try:return self._exchange_frame(self.port,op,args,n,f,important,slow)
            finally:
                # Native UART returns to receive on the final TX IRQ.
                self._next_request=time.monotonic()+.003
        except (MotionCancelled,ValueError):
            raise
        except Exception as exc:
            detail="TX {}: {}".format(f.hex(" ").upper(),exc)
            self._record("ERROR",f,detail,True)
            raise IOError(detail) from exc
    def _exchange_frame(self,port,op,args,n,f,important,slow,before_send=None):
        port.reset_input_buffer()
        if before_send is not None:before_send()
        self._record("TX attempted",f,important=important)
        if port.write(f)!=len(f):raise IOError("Partial factory write; outcome unknown. No automatic retry.")
        # Serial.write already uses a finite write timeout. On Windows
        # pySerial.flush polls the driver's output queue without a deadline;
        # a stalled USB adapter can strand the only serial worker there.
        # Reading the validated reply provides end-to-end confirmation.
        # Do not reset/discard pending TX or retransmit the command.
        timeout=port.timeout
        try:
            if slow and timeout is not None and timeout<3:port.timeout=3
            if self.echo is True:
                # On a shared adapter, read known echo and reply together so
                # a failed transaction occupies only one response window.
                if self.shared_endpoint is not None:
                    combined=port.read(len(f)+n+2)
                    echoed,raw=combined[:len(f)],combined[len(f):]
                else:
                    echoed=port.read(len(f))
                self._record("ECHO",echoed,important=important)
                if echoed!=f:raise IOError("Serial echo mismatch")
            if self.echo is not True or self.shared_endpoint is None:raw=port.read(n+2)
            self._record("RX",raw,important=important)
            # Discover echo only with the read-only native identity request.
            # Never retransmit a write or accept an unchecked response.
            if self.echo is None and op==0x8d and args[0] in (0xfe,0,2,SHARED_UART_SELECTOR):
                try:
                    value=parse_reply(raw,self.address,n)
                    if ((args[0]==0xfe and value in (0x4f533432,0xffffffff)) or
                        (args[0]==0 and value in (0,1,2)) or (args[0]==2 and value==self.address) or
                        (args[0]==SHARED_UART_SELECTOR and value in (SHARED_UART_SIGNATURE,0xffffffff))):
                        self.echo=False;return value
                except IOError:
                    pass
                if raw.startswith(f):
                    tail=port.read(len(f))
                    self._record("ECHO",f,important=True)
                    reply=raw[len(f):]+tail
                    value=parse_reply(reply,self.address,n)
                    if args[0]==0 and value not in (0,1,2) or args[0]==2 and value!=self.address:raise IOError("Echo received but native field invalid")
                    self.echo=True;return value
            return parse_reply(raw,self.address,n)
        finally:
            if port.timeout!=timeout:port.timeout=timeout
    def query(self,index):
        if not 0<=index<len(FIELDS):raise ValueError("Unknown field")
        return self.exchange(0x8d,[index],4)
    def verify_shared_adapter(self):
        if self.exchange(0x8d,[SHARED_UART_SELECTOR],4)!=SHARED_UART_SIGNATURE:
            raise SharedUARTFirmwareError()
    def identify(self):
        # Identity selectors are metadata, not an admission requirement.
        abi=None;interface="Native diagnostics (unversioned)"
        try:
            signature=self.exchange(0x8d,[0xfe],4)
            if signature==0x4f533432:
                abi=self.exchange(0x8d,[0xfd],4)
                interface="factory-core ABI "+str(abi&0xffff)
            elif signature==0xffffffff:
                abi=0;interface="legacy R02 (unversioned)"
        except IOError:
            pass
        mode=self.query(0);address=self.query(2)
        if mode not in (0,1,2) or address!=self.address:
            raise IOError("Native mode/address readback invalid: mode={}, address=0x{:02X}".format(mode,address))
        self.abi=abi;self.interface=interface
        if abi not in (0,0x00010001,0x00010002,0x00010003,0x00010004,0x00010005):
            # Capability discovery is session-sticky: a failed optional
            # signature read must not silently downgrade a known controller.
            # Operations requiring the extension still verify live status.
            try:detected=self.exchange(0x8d,[0xed],4)==0x52303232
            except IOError:detected=False
            self.rework=bool(getattr(self,"rework",False) or detected)
        return mode
    def guarded_supported(self):
        return getattr(self,"rework",False) or getattr(self,"abi",None) in (0x00010002,0x00010003,0x00010004,0x00010005)
    def finite_supported(self):
        return getattr(self,"rework",False) or self.abi in (0x00010003,0x00010004,0x00010005)
    def profiles_supported(self):
        return getattr(self,"rework",False) or self.abi in (0x00010004,0x00010005)
    def encoder_sample(self,mode):
        return self.encoder_sample_checked(mode)
    def encoder_sample_checked(self,mode,check=None):
        # Factory 0x30 returns six data bytes only in calibrated closed loop.
        # Check cancellation between individual serial transactions instead
        # of waiting for four validation queries plus a position read.
        check=check or (lambda:None)
        if mode not in (1,2):return None
        for i,v in ((34,0),(35,1),(36,1),(37,1)):
            check()
            if self.query(i)!=v:return None
        return self._read_encoder_count(check)

    def encoder_sample_from_snapshot(self,data,check):
        """Reuse freshly validated read-only calibration fields in Studio."""
        check()
        if data[0] not in (1,2) or any(data[i]!=v for i,v in ((34,0),(35,1),(36,1),(37,1))):
            return None
        return self._read_encoder_count(check)

    def _read_encoder_count(self,check):
        check()
        start=time.monotonic()
        count=self.exchange(0x30,[],6)
        check()
        return (start+time.monotonic())/2,count

    def report(self):
        self.identify()
        data=[self.query(i) for i in range(len(FIELDS))]
        if data[0] not in (0,1,2) or data[2]!=self.address or data[6] not in (0,1,2):
            raise IOError("Not a verified controller diagnostic response")
        return data
    def pc_inhibited(self):
        self.identify()
        if not self.guarded_supported():raise ValueError("Native output interlock not confirmed")
        value=self.exchange(0x8d,[0xfc],4)
        if value not in (0,1):raise IOError("Invalid inhibit readback")
        return bool(value)
    def inhibit(self):
        # The connected controller's previously verified capability is
        # sufficient to issue Disable. Do not delay cutoff for identity
        # or optional revision readbacks. Verify the actual result after it.
        if not self.guarded_supported():self.identify()
        if not self.guarded_supported():raise ValueError("Native output interlock not confirmed")
        if self.exchange(0x8e,[0],1)!=1:raise IOError("Output inhibit rejected")
        if self.exchange(0x8d,[0xfc],4)!=1 or self.query(24)!=0 or self.exchange(0x3a,[],1)!=2:
            raise IOError("Output inhibit not confirmed; use independent stop")
        # PID rollback and the standalone client also call inhibit directly.
        # Do not rely on the dashboard's subsequent gate verification.
        if getattr(self,"rework",False) and (self.exchange(0x8d,[0xf6],4)!=0 or self.query(25)!=0):
            raise IOError("Native PWM gate shutdown or motion stop not confirmed; use independent stop")
    def select_mode(self,mode):
        if mode not in (0,1,2):raise ValueError("Invalid factory mode")
        if not self.pc_inhibited() or self.query(24) or self.query(25) or self.query(19)!=65535:
            raise ValueError("Inhibit output, stop motion and clear saved motion first")
        if self.query(0)==mode:return
        if self.exchange(0x8e,[mode+1],1)!=1:raise IOError("Mode selection rejected; no retry")
        if self.identify()!=mode or not self.pc_inhibited() or self.query(24) or self.query(31):
            raise IOError("Mode or disabled state not confirmed; do not enable")
    def acknowledge_stall(self):
        # Use original acknowledgement only with verified output inhibited.
        if not self.pc_inhibited() or self.query(24) or self.query(25):
            raise ValueError("Disable output before acknowledging stall")
        if not self.query(26):return
        if self.exchange(0x3d,[],1)!=1:raise IOError("Stall acknowledgement rejected")
        for _ in range(15):
            if not self.query(26):
                self.disabled()
                return
            time.sleep(.05)
        raise IOError("Stall acknowledgement not confirmed; inspect controller")
    def calibration_fault(self):
        if not getattr(self,"rework",False) and getattr(self,'abi',0)!=0x00010004:return None
        raw=self.exchange(0x8d,[0xf3],4)
        if raw==0xffffffff:return None
        if raw not in (0,1):raise IOError('Invalid calibration fault readback')
        return bool(raw)
    def prepare_protected_uart_enable(self,allow_protection=False,cancel=None):
        # The factory default can be Protection OFF. Do not leave the user
        # with a permanently disabled Hold button, and never silently change
        # protection. The caller obtains explicit consent before this path.
        def check():
            if cancel is not None and cancel.is_set():raise ValueError("Enable cancelled before transmission")
        check()
        self.disabled()
        if self.query(0)!=2:raise ValueError("Apply UART mode first")
        protection=self.query(7)
        if protection==0 and allow_protection:
            check()
            self.write_setting("Protection (1=on)",1)
        elif protection!=1:
            raise ValueError("Enable Protection before UART holding")
        check()
        self.disabled()
        if self.query(0)!=2 or self.query(7)!=1:
            raise IOError("UART mode or protection readback changed; no enable")
        check()
        return self.release_inhibit(cancel)

    def release_inhibit(self,cancel=None):
        if not self.pc_inhibited():raise ValueError("Assert PC inhibit before explicit enable")
        if self.calibration_fault():raise ValueError("Calibration sweep failed. Correct the cause and recalibrate locally before enabling.")
        if cancel is not None and cancel.is_set():raise ValueError("Enable cancelled before transmission")
        if getattr(self,"rework",False):
            for selector,expected in ((0xed,0x52303232),(0xf2,0),(0xf3,0),(0xf6,0)):
                if cancel is not None and cancel.is_set():raise ValueError("Enable cancelled before transmission")
                if self.exchange(0x8d,[selector],4)!=expected:
                    raise ValueError("Native enable blocked: signature, fault or disabled PWM gates not confirmed")
            if self.exchange(0x8d,[0xf1],4) not in (0,4):
                raise ValueError("Native calibration state invalid for enable")
            if cancel is not None and cancel.is_set():raise ValueError("Enable cancelled before transmission")
        if motion_exchange(self,0x8e,[4],1,cancel)!=1:raise ValueError("Enable rejected by factory-core interlock")
        if self.pc_inhibited():raise IOError("Inhibit release not confirmed")
        # External EN can remain inactive. Return actual drive state, not an ACK.
        for _ in range(10):
            if cancel is not None and cancel.is_set():
                raise ValueError("Enable interrupted; Disable requested")
            drive=self.query(24)
            if drive not in (0,1):raise IOError("Invalid drive-enable readback")
            if drive==1:
                if getattr(self,"rework",False) and self.exchange(0x8d,[0xf6],4)!=3:
                    raise IOError("Native enabled PWM gates not confirmed; use Disable")
                return True
            time.sleep(.05)
        if getattr(self,"rework",False) and self.exchange(0x8d,[0xf6],4)!=0:
            raise IOError("Drive flag disabled but PWM gate shutdown not confirmed; use Disable")
        return False
    def limit_state(self):
        if getattr(self,"abi",0)!=0x00010005:return None
        flags=self.exchange(0x8d,[0xf8],4)
        lower=self.exchange(0x8d,[0xf7],4)
        upper=self.exchange(0x8d,[0xf6],4)
        observation=self.exchange(0x8d,[0xf5],4)
        if flags>15 or self.exchange(0x8d,[0xf8],4)!=flags:
            raise IOError("Travel limit state changed during readback")
        if flags&2 and (not flags&1 or not 0<((upper-lower)&0xffffffff)<=0x40000000):
            raise IOError("Invalid native travel window")
        return flags,lower,upper,observation

    def limit_action(self,action):
        mode=self.identify()
        if self.abi!=0x00010005 or action not in (5,6,7,8):
            raise ValueError("Travel capture requires experimental ABI 5")
        if not self.pc_inhibited() or self.query(24) or self.query(25):
            raise ValueError("Disable output and stop motion before changing limits")
        if self.exchange(0x8d,[0xfb],4)!=1:
            raise ValueError("Establish Studio ownership first")
        if action!=8:
            if mode not in (1,2):raise ValueError("Select calibrated FOC or UART")
            first=self.limit_state()
            a=self.encoder_sample(mode)
            time.sleep(.12)
            b=self.encoder_sample(mode)
            second=self.limit_state()
            if a is None or b is None or abs(signed_delta48(b[1],a[1]))>2 or first[3]==second[3]:
                raise ValueError("Stop the shaft at the endpoint and wait for fresh stationary encoder readings")
        if self.exchange(0x8e,[action],1)!=1:
            raise ValueError("Travel action refused; inspect calibration, endpoint order or latched fault")
        state=self.limit_state()
        if state[0]!={5:1,6:3,7:7,8:0}[action]:
            raise IOError("Travel limit readback differs; no retry")
        return state

    def trial_supported(self):
        return self.exchange(0x8d,[0xfa],4)==0x54554e45
    def trial_active(self):
        if not self.trial_supported():return False
        value=self.exchange(0x8d,[0xf4],4)
        if value not in (0,1):raise IOError("Invalid temporary tuning state")
        return bool(value)
    def stage_trial_gains(self,gains,cancel=None):
        def check():
            if cancel is not None and cancel.is_set():raise ValueError("Gain staging cancelled")
        check()
        self.disabled()
        check()
        if self.identify()!=2 or not self.trial_supported() or not self.pc_inhibited() or self.trial_active():
            raise ValueError("Temporary tuning requires inhibited idle UART and no active trial")
        if len(gains)!=3 or any(type(v) is not int or not 0<=v<=65535 for v in gains):
            raise ValueError("Invalid native PID gains")
        for i,v in enumerate(gains):
            check()
            if self.exchange(0xa7+i,[v>>8,v&255],1)!=1 or self.query(21+i)!=v:
                raise IOError("Temporary gain rejected or readback differs")
        check()
        if not self.trial_active():raise IOError("Temporary gain state not confirmed")
    def profile_config(self):
        if self.identify()!=2 or not self.profiles_supported():
            raise ValueError("Trajectory configuration requires experimental ABI 4 in UART mode")
        raw=self.exchange(0x8d,[0xf9],4)
        curve,shift=raw>>8,raw&255
        if curve in (0,1,2) and shift<=12:return curve,shift
        if curve in (129,130) and shift>>4<=12 and shift&15<=12 and self.exchange(0x8d,[0xec],4)==0x41535931:
            return curve,shift
        raise IOError("Invalid native trajectory configuration")
    def configure_profile(self,curve,ramp_shift,cancel=None):
        def check():
            if cancel is not None and cancel.is_set():raise MotionCancelled("Move cancelled before profile transmission")
        check()
        if type(curve) is not int or type(ramp_shift) is not int:
            raise ValueError("Invalid native trajectory shape or ramp")
        if curve in (129,130) and 0<=ramp_shift<=255 and ramp_shift>>4<=12 and ramp_shift&15<=12:
            if self.exchange(0x8d,[0xec],4)!=0x41535931:
                raise ValueError("Controller does not support independent ramps")
        elif not (0<=curve<=2 and 0<=ramp_shift<=12):
            raise ValueError("Invalid native trajectory shape or ramp")
        old=self.profile_config()
        check()
        if self.exchange(0x8d,[0xfb],4)!=1 or self.query(25)!=0:
            raise ValueError("Establish Studio ownership and idle native motion before trajectory changes")
        check()
        if old==(curve,ramp_shift):return
        if self.exchange(0xa6,[curve,ramp_shift],1)!=1:
            raise IOError("Trajectory configuration rejected")
        if self.profile_config()!=(curve,ramp_shift):
            raise IOError("Trajectory configuration readback differs")
    def start_increment(self,degrees,speed_raw,profile=None,cancel=None,expected_geometry=None,absolute=False,expected_direction=None):
        # No automatic mode change, enable, retry or continuous velocity.
        def check():
            if cancel is not None and cancel.is_set():raise MotionCancelled("Move cancelled before transmission")
        def query(i):
            check();return self.query(i)
        check()
        if self.identify()!=2 or not self.finite_supported():
            raise ValueError("Select UART on factory-core ABI 3 before movement")
        check()
        if self.exchange(0x8d,[0xfb],4)!=1 or self.pc_inhibited():
            raise ValueError("Explicitly disable and enable via Studio first")
        required={7:1,19:65535,24:1,25:0,26:0,31:1,34:0,35:1,36:1,37:1,39:0}
        if any(query(i)!=v for i,v in required.items()) or self.exchange(0x3a,[],1)!=1:
            raise ValueError("Motor not ready, calibrated, protected, enabled and idle")
        def check_native_motion():
            if not getattr(self,"rework",False):return
            for selector,expected in ((0xed,0x52303232),(0xf2,0),(0xf3,0),(0xf6,3)):
                check()
                if self.exchange(0x8d,[selector],4)!=expected:
                    raise ValueError("Native motion signature, fault or PWM gate state invalid")
            check()
            if self.exchange(0x8d,[0xf1],4) not in (0,4):
                raise ValueError("Native calibration state invalid for motion")
        check_native_motion()
        geometry=(query(11),query(3))
        if expected_geometry is not None and geometry!=expected_geometry:
            raise ValueError("Motor geometry changed; no absolute move sent")
        args,count=plan_increment(degrees,*geometry,speed_raw,absolute=absolute)
        if self.abi==0x00010005 and not getattr(self,"rework",False):
            flags,lower,upper,_=self.limit_state()
            if flags&8:raise ValueError("Native travel fault latched")
            if flags&4:
                sample=self.encoder_sample(2)
                if sample is None:raise ValueError("No calibrated position for travel check")
                ppr=pulses_per_revolution(self.query(11),self.query(3))
                distance=(count*65536+ppr-1)//ppr
                current=sample[1]&0xffffffff
                target=(current+(distance if args[0]&128 else -distance))&0xffffffff
                width=(upper-lower)&0xffffffff
                if ((current-lower)&0xffffffff)>width or ((target-lower)&0xffffffff)>width:
                    raise ValueError("Requested increment exceeds the captured travel window")
        check()
        if profile is not None:
            self.configure_profile(*profile,cancel=cancel)
        elif self.profiles_supported():
            self.configure_profile(0,0,cancel=cancel)
        if expected_geometry is not None and (query(11),query(3))!=expected_geometry:
            raise ValueError("Motor geometry changed during admission; no absolute move sent")
        # A profile write can outlast the status used for admission.
        # Confirm native gates and faults again before dispatching FD.
        check_native_motion()
        if expected_direction is not None and query(5)!=expected_direction:
            raise ValueError("Direction changed during admission; no move sent")
        check()
        if motion_exchange(self,0xfd,list(args),1,cancel)!=1:
            raise IOError("Native finite move rejected; no automatic retry")
        return count

    def disabled(self):
        # Factory refresh can re-enable after menu changes outside CR_UART.
        # Require the actual UART mode, not the EN label alone.
        mode=self.identify()
        if self.guarded_supported():
            if not self.pc_inhibited():raise ValueError("Assert PC output inhibit before changing settings.")
        elif mode!=2:
            raise ValueError("Legacy controller: select UART before changing settings.")
        if any(self.query(i)!=0 for i in (24,25,31)) or self.exchange(0x3a,[],1)!=2:
            raise ValueError("Stop motion and confirm disabled drive before changing settings.")
        if getattr(self,"rework",False) and self.exchange(0x8d,[0xf6],4)!=0:
            raise ValueError("Native PWM gate shutdown not confirmed.")
    def stop_disable(self):
        if self.guarded_supported():
            self.inhibit();return
        mode=self.identify()
        if self.guarded_supported():
            self.inhibit();return
        if mode!=2:raise ValueError("Software stop is available in CR_UART only; use independent hardware stop in other modes.")
        # Disable first rather than waiting for a motion stop acknowledgement.
        # No enable command is available here. A serial failure cannot prove
        # output is disabled; the operator's independent stop is mandatory.
        if self.exchange(0xf3,[0],1)!=1:raise IOError("Disable command rejected; use independent hardware stop.")
        if self.exchange(0xf7,[],1)!=1:raise IOError("Stop command rejected; use independent hardware stop.")
        for _ in range(10):
            try:self.disabled();return
            except ValueError:time.sleep(.05)
        raise IOError("Drive disable not confirmed; use independent hardware stop.")
    def apply_system_settings(self,draft,baseline,cancel=None,progress=None):
        draft=validate_system(draft,baseline)
        def check():
            if cancel is not None and cancel.is_set():raise ValueError("Settings apply cancelled; reload")
        def read():
            raw={}
            for key in SYSTEM_SETTINGS:
                check();field=SETTINGS[key][3];raw[field]=self.query(field)
            check()
            return system_values(raw)
        check()
        self.disabled()
        mode=self.query(0)
        if read()!=baseline:raise ValueError("System settings changed on controller; read current values")
        changed=[(key,value) for key,value in draft.items() if value!=baseline[key]]
        expected=dict(baseline);verified=[]
        try:
            for i,(key,value) in enumerate(changed):
                check()
                if self.query(0)!=mode or read()!=expected:
                    raise ValueError("Controller settings changed during apply")
                check()
                if progress:progress("Writing "+key,i,len(changed))
                self.write_setting(key,value)
                verified.append(key);expected[key]=value
                if progress:progress("Verified "+key,i+1,len(changed))
            check()
            if progress:progress("Reading system settings")
            self.disabled()
            if self.query(0)!=mode or read()!=draft:raise IOError("System settings readback differs; reload")
        except (ValueError,OSError) as exc:
            raise IOError("Verified before failure: {}. Reload controller settings; no automatic retry. {}".format(", ".join(verified) or "none",exc)) from exc
        return draft

    def apply_configuration(self,draft,baseline,cancel=None):
        draft=validate_configuration(draft)
        if cancel is not None and cancel.is_set():raise ValueError("Settings apply cancelled before transmission")
        self.disabled()
        live=configuration_values(self.report())
        if live!=baseline:
            raise ValueError("Controller settings changed; refresh before applying")
        changed=[name for name in draft if draft[name]!=live[name]]
        verified=[]
        try:
            for name in changed:
                # An explicit Disable must not wait through an entire
                # multi-setting flash transaction. Complete the current
                # verified write, then stop before the next command.
                if cancel is not None and cancel.is_set():raise ValueError("Settings apply cancelled between writes")
                value=draft[name]
                if name in SETTINGS:self.write_setting(name,value)
                else:self.write_tuning(name,value)
                verified.append(name)
            if cancel is not None and cancel.is_set():raise ValueError("Settings apply cancelled after verified writes")
        except Exception as exc:
            raise IOError("Verified before failure: {}. Remaining state unknown; refresh. {}".format(", ".join(verified) or "none",exc)) from exc
        data=self.report()
        if configuration_values(data)!=draft:
            raise IOError("Final readback differs; refresh and inspect, no automatic retry")
        return len(verified),data

    def change_transport(self,baud,address,cancel=None):
        """One native persistent setter, then read-only endpoint reconciliation.

        Factory replies at the NEW baud/address. Do not interpret the old
        endpoint's timeout as permission to repeat the setting write.
        """
        if getattr(self,"shared_endpoint",None) is not None:
            raise ValueError("Set baud and address from the controller menu or connect it individually to make this change.")
        bauds=(9600,19200,25000,38400,57600,115200)
        if type(baud) is not int or baud not in bauds or type(address) is not int or not 0xe0<=address<=0xe9:
            raise ValueError("Invalid factory UART settings")
        if cancel is not None and cancel.is_set():raise ValueError("Transport change cancelled")
        mode=self.identify()
        if self.exchange(0x8d,[0xe7],4)!=0x55415231:
            raise ValueError("Controller does not advertise guarded UART configuration")
        self.disabled()
        if self.exchange(0x8d,[0xfb],4)!=1 or self.exchange(0x8d,[0xf2],4)!=0:
            raise ValueError("Require Studio ownership and healthy storage")
        old=(self.query(1),self.query(2))
        new=(baud,address)
        if old!=(self.port.baudrate,self.address):
            raise IOError("Host and controller UART settings differ")
        if old==new:return new
        if old[0]!=baud and old[1]!=address:
            raise ValueError("Change only baud or address at one time")
        def endpoint(pair):
            self.port.baudrate=pair[0];self.address=pair[1];self.echo=None
            self.port.reset_input_buffer()
        def verify(pair):
            if self.identify()!=mode or (self.query(1),self.query(2))!=pair:
                raise IOError("Transport readback differs")
            self.disabled()
            if self.exchange(0x8d,[0xfb],4)!=1 or self.exchange(0x8d,[0xf2],4)!=0:
                raise IOError("Ownership or storage not confirmed after handoff")
        if old[0]!=baud:
            # Check that this USB serial driver accepts the baud before
            # requesting a persistent change on the board.
            try:self.port.baudrate=baud
            finally:self.port.baudrate=old[0]
            self.port.reset_input_buffer()
            verify(old)
        if cancel is not None and cancel.is_set():raise ValueError("Transport change cancelled")
        op,arg=(0x8a,bauds.index(baud)+1) if baud!=old[0] else (0x8b,address-0xe0)
        try:self.exchange(op,[arg],1)
        except IOError:pass  # Expected when reply has already moved.
        # Once the write was attempted, reconcile even after cancellation.
        # Only read requests may be repeated; never send the setter again.
        for pair in (new,old):
            endpoint(pair)
            for _ in range(2):
                try:verify(pair)
                except (IOError,ValueError):time.sleep(.15)
                else:
                    if pair==new:return new
                    raise IOError("Controller retained original UART settings; no retry")
        endpoint(new)
        raise IOError("UART change outcome unknown; check OLED baud/address and reconnect. No setter retried.")
    def write_setting(self,name,value):
        op,lo,hi,field,expected=SETTINGS[name]
        if type(value) is not int or not lo<=value<=hi:raise ValueError("Value outside menu range")
        self.disabled()
        if self.query(field)==expected(value):return expected(value)
        if self.exchange(op,[value&255],1)!=1:raise IOError("Factory write rejected; no retry")
        self.disabled()
        actual=self.query(field)
        if actual!=expected(value):raise IOError("Readback differs; do not retry automatically")
        return actual
    def write_tuning(self,name,value):
        op,field=TUNING[name]
        if type(value) is not int or not 0<=value<=(1200 if op==0xa5 else 65535):raise ValueError("Raw range exceeded")
        self.disabled()
        if self.query(field)==value:return value
        if self.exchange(op,[value>>8,value&255],1)!=1:raise IOError("Factory tuning rejected")
        self.disabled()
        if self.query(field)!=value:raise IOError("Readback differs; no retry")
        return value

def show(i,v):
    if v is None:return "—"
    if i==0:return {0:"CR_OPEN",1:"CR_vFOC",2:"CR_UART"}.get(v,str(v))
    if i==6:return {0:"L",1:"H",2:"Hold"}.get(v,str(v))
    if i==2:return "0x%02X"%v
    if i in (27,28,29,32,38,42,43) and v&0x80000000:return str(v-0x100000000)
    return str(v)

def report_text(data):
    return "Factory-core R02 diagnostic report\n"+time.strftime("%Y-%m-%d %H:%M:%S")+"\n"+"\n".join("%s: %s"%(name,show(i,data[i])) for i,name in enumerate(FIELDS))

def gui(c, parent=None, on_close=None):
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    from concurrent.futures import ThreadPoolExecutor
    plot_lines=None
    if __package__=="studio.core":
        from .. import plot_lines

    # Inside main Studio, use its existing root and theme, not another window.
    standalone=parent is None
    root=tk.Tk() if standalone else ttk.Frame(parent)
    if standalone:
        root.title("OpenSERVO42C Studio — Factory core")
        root.geometry("920x660")
        root.configure(bg="#20252d")
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background="#20252d",foreground="#e2e8ef",fieldbackground="#151a21")
        style.configure("Treeview",background="#151a21",fieldbackground="#151a21",foreground="#e2e8ef")
        style.configure("TButton",background="#354252")
        style.map("TButton",background=[("active","#465a71")])
    else:
        root.place(x=0,y=0,relwidth=1,relheight=1);root.lift()
    worker=ThreadPoolExecutor(max_workers=1)
    pending=None
    cache=[]
    baseline={}
    history=deque(maxlen=1200)
    last_encoder=None
    relative_counts=0
    active=True
    last_poll=0.0
    healthy=False
    stop_queued=False
    tune_cancel=threading.Event()
    command_cancel=threading.Event()
    fault_ready=False
    tuning_supported=False
    tune_ready=False
    controls=[]
    main=ttk.Frame(root,padding=12);main.pack(fill="both",expand=True)
    header=ttk.Frame(main);header.pack(fill="x",pady=(0,8))
    ttk.Label(header,text="OpenSERVO42C Studio  |  Factory core",font=("TkDefaultFont",14,"bold")).pack(side="left")
    status=tk.StringVar(value="Reading controller configuration…")
    ttk.Label(main,textvariable=status,wraplength=740).pack(fill="x",pady=(0,5))
    ttk.Label(main,text="Experimental hardware build. Use independent power removal. No automatic motion or enable.",wraplength=740).pack(anchor="w")
    tabs=ttk.Notebook(main);tabs.pack(fill="both",expand=True,pady=6)
    dash=ttk.Frame(tabs,padding=12);tabs.add(dash,text="Dashboard")
    setup=ttk.Frame(tabs,padding=12);tabs.add(setup,text="Motor setup")
    trace=ttk.Frame(tabs,padding=12);tabs.add(trace,text="Live trace")
    tune_tab=ttk.Frame(tabs,padding=12);tabs.add(tune_tab,text="PID tuning")
    limit_tab=ttk.Frame(tabs,padding=12);tabs.add(limit_tab,text="Travel limits")
    diag=ttk.Frame(tabs,padding=12);tabs.add(diag,text="Diagnostics")
    metrics=ttk.Frame(dash);metrics.pack(fill="x",pady=(0,8))
    variables={}
    for i,(field,title) in enumerate(((0,"Operating mode"),(24,"Drive"),(26,"Stall"),(33,"Encoder angle"),(27,"Position error"),(4,"Current command"))):
        box=ttk.LabelFrame(metrics,text=title,padding=8);box.grid(row=i//3,column=i%3,sticky="nsew",padx=4,pady=4)
        metrics.columnconfigure(i%3,weight=1)
        var=tk.StringVar(value="—");variables[field]=var
        ttk.Label(box,textvariable=var,font=("TkDefaultFont",15,"bold")).pack(anchor="w")
    control=ttk.LabelFrame(dash,text="Motor control",padding=8);control.pack(fill="x",pady=8)
    mode_choice=tk.StringVar(value="FOC")
    modes=("OPEN","FOC","UART")
    picker=ttk.Combobox(control,textvariable=mode_choice,values=modes,state="readonly",width=10)
    picker.pack(side="left")
    mode_readback=tk.StringVar(value="PC inhibit: unknown")
    ttk.Label(dash,textvariable=mode_readback).pack(anchor="w")
    ttk.Label(dash,text="FOC / OPEN follow external STEP/DIR. For PC rotation select UART, disable, apply mode and explicitly enable. Calibration uses the controller menu.",wraplength=720).pack(anchor="w",pady=8)
    motion=ttk.LabelFrame(dash,text="Manual rotation — finite native UART move",padding=8);motion.pack(fill="x",pady=8)
    degrees=tk.StringVar(value="10");raw_speed=tk.StringVar(value="1")
    ttk.Label(motion,text="Degrees").pack(side="left")
    ttk.Entry(motion,textvariable=degrees,width=8).pack(side="left",padx=4)
    ttk.Label(motion,text="Native speed (raw)").pack(side="left")
    ttk.Entry(motion,textvariable=raw_speed,width=5).pack(side="left",padx=4)
    trajectory=ttk.Frame(dash);trajectory.pack(fill="x",pady=3)
    curve_choice=tk.StringVar(value="Factory constant")
    ramp_choice=tk.StringVar(value="64")
    curves=("Factory constant","Trapezoid","S-curve")
    ttk.Label(trajectory,text="Velocity profile").pack(side="left")
    curve_box=ttk.Combobox(trajectory,textvariable=curve_choice,values=curves,state="disabled",width=18)
    curve_box.pack(side="left",padx=4)
    ttk.Label(trajectory,text="Ramp length (native ticks)").pack(side="left")
    ramp_box=ttk.Combobox(trajectory,textvariable=ramp_choice,values=tuple(str(1<<n) for n in range(13)),state="disabled",width=7)
    ramp_box.pack(side="left",padx=4)
    move_state=tk.StringVar(value="No move commanded")
    ttk.Label(dash,textvariable=move_state,wraplength=720).pack(anchor="w")
    motion_ready=False
    tune_profile=tk.StringVar(value="Balanced")
    tune_result=tk.StringVar(value="Awaiting controller capability and disabled output.")
    ttk.Label(tune_tab,text="Automatic PID trials",font=("TkDefaultFont",14,"bold")).pack(anchor="w",pady=4)
    ttk.Label(tune_tab,text="Compares one gain at a time around the existing PID, repeats the baseline and a promising candidate. Up to nine forward/reverse pairs of 10° at low native speed. Temporary gains revert on Disable; no automatic flash writes.",wraplength=690).pack(anchor="w",pady=6)
    ttk.Combobox(tune_tab,textvariable=tune_profile,values=PROFILES,state="readonly",width=25).pack(anchor="w")
    ttk.Label(tune_tab,textvariable=tune_result,wraplength=690).pack(anchor="w",pady=8)
    recommendation=None
    def start_tune():
        nonlocal recommendation
        if not healthy or not tune_ready or pending is not None:return
        if not messagebox.askyesno("Automatic PID trial","Uncouple and secure the motor, leave clearance, use current-limited power and an independent cutoff. Run up to eighteen short movements? This does not save gains."):return
        tune_cancel.clear();recommendation=None
        objective=tune_profile.get()
        tune_result.set("Running bounded temporary trials. Disable cancels; use independent cutoff for immediate stop.")
        def work():
            result=run_trials(c,objective,tune_cancel)
            return result,read_full()
        def done(result):
            nonlocal recommendation
            value,full=result;display_full(full)
            recommendation=value["recommended"]["gains"]
            tune_result.set("{}; original gains restored. Recommended Kp/Ki/Kd: {}. Review and explicitly apply via Motor setup.".format(value["reason"],recommendation))
        submit(work,done,"Running PID trials…")
    def use_recommendation():
        if recommendation is None:return
        for name,v in zip(("Kp raw","Ki raw","Kd raw"),recommendation):editors[name].set(str(v))
        tabs.select(setup)
        status.set("Recommended gains copied to editors only. Review before Apply.")
    tune_button=ttk.Button(tune_tab,text="Run automatic trials",command=start_tune,state="disabled");tune_button.pack(anchor="w")
    use_button=ttk.Button(tune_tab,text="Review recommended gains",command=use_recommendation,state="disabled");use_button.pack(anchor="w",pady=4)
    ttk.Label(tune_tab,text="Host-sampled comparison, not control-rate tuning. Quiet is an effort proxy, not measured noise. Use only after physical calibration and normal motion have been established.",wraplength=690).pack(anchor="w",pady=8)
    limits_ready=False
    limit_mode=0
    limit_readback=tk.StringVar(value="Native travel limits unavailable until ABI 5 connects")
    ttk.Label(limit_tab,text="Calibrated travel window",font=("TkDefaultFont",14,"bold")).pack(anchor="w",pady=4)
    ttk.Label(limit_tab,text="Disable output. Move the shaft by hand to the lower calibrated-angle endpoint and capture it. Capture the upper endpoint, then arm the window from inside it.",wraplength=690).pack(anchor="w",pady=5)
    ttk.Label(limit_tab,textvariable=limit_readback,wraplength=690).pack(anchor="w",pady=8)
    limit_bar=ttk.Frame(limit_tab);limit_bar.pack(fill="x",pady=6)
    ttk.Label(limit_tab,text="FOC/UART only. A reboot discards the limits. Software limits do not replace physical endstops or independent power removal. Leave stopping clearance.",wraplength=690).pack(anchor="w",pady=8)
    def show_limits(state):
        if state is None:
            limit_readback.set("Native travel limits unavailable on this firmware");return
        flags,lo,hi,_=state
        name="Fault latched" if flags&8 else "Armed" if flags&4 else "Captured, not armed" if flags&2 else "Lower captured" if flags&1 else "Not configured"
        span=" | window {:.3f}°".format(((hi-lo)&0xffffffff)*360.0/65536) if flags&2 else ""
        limit_readback.set(name+span+(" | lower 0x{:08X}".format(lo) if flags&1 else "")+(" | upper 0x{:08X}".format(hi) if flags&2 else ""))
    def change_limits(action):
        if not healthy or not limits_ready or pending is not None:return
        if action==8 and not messagebox.askyesno("Clear travel window","Clear captured limits and any travel fault? Output remains inhibited."):return
        def work():return c.limit_action(action)
        def done(state):
            show_limits(state);status.set("Native travel limit action verified.")
        submit(work,done,"Updating native travel limits…")
    limit_buttons=[]
    for action,label in ((5,"Capture lower"),(6,"Capture upper"),(7,"Arm limits"),(8,"Clear limits")):
        b=ttk.Button(limit_bar,text=label,command=lambda a=action:change_limits(a),state="disabled")
        b.pack(side="left",padx=3);limit_buttons.append((action,b))
    trace_label=tk.StringVar(value="Encoder position and estimated RPM: awaiting closed-loop samples")
    ttk.Label(dash,textvariable=trace_label,wraplength=690).pack(anchor="w",pady=4)
    tracebar=ttk.Frame(trace);tracebar.pack(fill="x")
    ttk.Label(trace,textvariable=trace_label,wraplength=690).pack(anchor="w",pady=4)
    ttk.Label(trace,text="Sequential host snapshots, not control-loop timing. OPEN does not expose a closed-loop encoder accumulator.",wraplength=690).pack(anchor="w")
    plot=tk.Canvas(trace,background="#151a21",highlightthickness=0,height=230);plot.pack(fill="both",expand=True,pady=5)
    def draw_trace(event=None):
        if plot_lines is None:plot.delete("all")
        else:plot_lines.clear(plot)
        w=max(plot.winfo_width(),80);h=max(plot.winfo_height(),80)
        if len(history)<2:
            plot.create_text(w/2,h/2,text="Waiting for closed-loop samples",fill="#bac6d4");return
        rows=list(history)[-180:]
        x0,x1=rows[0][0],rows[-1][0]
        ys=[r[1] for r in rows];lo,hi=min(ys),max(ys)
        if hi==lo:lo-=1;hi+=1
        plot.create_text(12,12,text="Relative encoder position (deg) | last {} samples".format(len(rows)),anchor="nw",fill="#bac6d4")
        pts=[]
        for x,y,*_ in rows:pts.extend((42+(w-54)*(x-x0)/max(x1-x0,0.001),h-24-(h-52)*(y-lo)/(hi-lo)))
        if plot_lines is None:plot.create_line(*pts,fill="#60a5fa",width=2)
        else:
            strokes=plot_lines.Strokes(plot)
            strokes.line(pts,"#60a5fa")
            strokes.paint()
        plot.create_text(6,30,text="{:.1f}".format(hi),anchor="nw",fill="#bac6d4")
        plot.create_text(6,h-24,text="{:.1f}".format(lo),anchor="nw",fill="#bac6d4")
    plot.bind("<Configure>",draw_trace)
    def record_trace(sample,data):
        nonlocal last_encoder,relative_counts
        if sample is None:
            last_encoder=None
            trace_label.set("Calibrated encoder reference unavailable")
            return
        now,count=sample
        if last_encoder is None or now-last_encoder[0]>4.0 or last_encoder[2]!=data[0]:
            history.clear();relative_counts=0;rpm=0.0
        else:
            prev_t,prev_count,_=last_encoder
            delta=signed_delta48(count,prev_count);relative_counts+=delta
            rpm=delta*60.0/(65536*max(now-prev_t,0.001))
        last_encoder=(now,count,data[0])
        err=data[27] if data[27]<0x80000000 else data[27]-0x100000000
        history.append((now,relative_counts*360.0/65536,rpm,err,data[24],data[25]))
        trace_label.set("Relative encoder {:.3f}° | estimated speed {:.2f} RPM | {} host samples".format(history[-1][1],rpm,len(history)))
        draw_trace()
    def export_trace():
        if not history:return
        path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                rows=list(history);origin=rows[0][0]
                with open(path,"w",newline="",encoding="utf-8") as f:
                    writer=csv.writer(f);writer.writerow(("elapsed_s","relative_deg","estimated_rpm","position_error_raw","drive_enabled","native_motion_state"))
                    writer.writerows((r[0]-origin,*r[1:]) for r in rows)
            except OSError as exc:status.set(str(exc))
    def clear_trace():
        nonlocal last_encoder,relative_counts
        history.clear();last_encoder=None;relative_counts=0;draw_trace()
        trace_label.set("Trace cleared; awaiting next sample")
    ttk.Button(tracebar,text="Save CSV",command=export_trace).pack(side="left")
    ttk.Button(tracebar,text="Clear",command=clear_trace).pack(side="left",padx=4)
    tree=ttk.Treeview(diag,columns=("name","value"),show="headings")
    tree.heading("name",text="Controller field");tree.heading("value",text="Value")
    tree.column("name",width=350);tree.column("value",width=160)
    for i,name in enumerate(FIELDS):tree.insert("","end",iid=str(i),values=(name,"—"))
    bar=ttk.Scrollbar(diag,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
    toolbar=ttk.Frame(setup);toolbar.pack(fill="x")
    ttk.Label(setup,text="Edit settings below. Apply saves only changed values, with verified readback. Output must be disabled.",wraplength=690).pack(anchor="w",pady=5)
    container=ttk.Frame(setup);container.pack(fill="both",expand=True)
    canvas=tk.Canvas(container,background="#20252d",highlightthickness=0)
    scroll=ttk.Scrollbar(container,orient="vertical",command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
    edit=ttk.Frame(canvas,padding=8);window=canvas.create_window((0,0),window=edit,anchor="nw")
    edit.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",lambda e:canvas.itemconfigure(window,width=e.width))
    editors={};readbacks={}
    current_name="Current index (0–12)"
    ttk.Label(edit,text="Setting").grid(row=0,column=0,sticky="w")
    ttk.Label(edit,text="Edit").grid(row=0,column=1)
    ttk.Label(edit,text="Live readback").grid(row=0,column=2,sticky="w")
    for i,name in enumerate(tuple(SETTINGS)+tuple(TUNING),1):
        label="Current command (0–2400, steps of 200)" if name==current_name else name
        ttk.Label(edit,text=label).grid(row=i,column=0,sticky="w",padx=4,pady=4)
        var=tk.StringVar(value="");editors[name]=var
        ttk.Entry(edit,textvariable=var,width=10).grid(row=i,column=1,padx=5)
        live=tk.StringVar(value="—");readbacks[name]=live
        ttk.Label(edit,textvariable=live).grid(row=i,column=2,sticky="w",padx=5)
    ttk.Label(edit,text="Ma is a nominal command, not measured amperes. Factory position PID uses Q9 and ACC uses Q11.",wraplength=480).grid(row=len(editors)+1,column=0,columnspan=3,sticky="w",pady=8)
    edit.columnconfigure(0,weight=1)
    def show_config_value(name,value):
        return "" if value is None else str(value*200 if name==current_name else value)
    def editor_values():
        values={name:int(var.get(),10) for name,var in editors.items()}
        value=values[current_name]
        if value%200:raise ValueError("Current command must be a multiple of 200")
        values[current_name]=value//200
        return validate_configuration(values)
    def import_config():
        path=filedialog.askopenfilename(filetypes=[("Factory profile","*.json")])
        if path:
            try:
                with open(path,encoding="utf-8") as f:values=parse_profile(f.read())
                for name,v in values.items():editors[name].set(show_config_value(name,v))
                status.set("Profile loaded into editors only; no controller changes.")
            except (OSError,ValueError) as exc:status.set(str(exc))
    def export_config():
        try:body=profile_text(dict(baseline))
        except ValueError as exc:status.set(str(exc));return
        path=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("Factory profile","*.json")])
        if path:
            try:
                with open(path,"w",encoding="utf-8") as f:f.write(body+"\n")
            except OSError as exc:status.set(str(exc))
    ttk.Button(toolbar,text="Import profile",command=import_config).pack(side="left")
    ttk.Button(toolbar,text="Export verified profile",command=export_config).pack(side="left",padx=4)
    def submit(fn,done,notice,allow_unhealthy=False):
        nonlocal pending
        if pending is not None:
            status.set("A serial operation is active; use the independent stop if needed.");return False
        if not healthy and not allow_unhealthy:
            status.set("Controller state unknown. Refresh or reconnect before writing.");return False
        status.set(notice)
        for b in controls:b.configure(state="disabled")
        stop_button.configure(state="normal")
        pending=(worker.submit(fn),done)
        return True
    def render_fields(data):
        for i,v in data.items():
            if i in variables:
                text=({0:"Disabled",1:"Enabled"}.get(v,str(v)) if i==24 else
                      {0:"No",1:"Yes"}.get(v,str(v)) if i==26 else show(i,v))
                variables[i].set(text)
    def read_full():
        data=c.report()
        inhibited=c.pc_inhibited() if c.abi in (0x00010002,0x00010003,0x00010004,0x00010005) else None
        return data,inhibited
    def display_full(result):
        nonlocal healthy,motion_ready,limits_ready,limit_mode,tune_ready,fault_ready
        data,inhibited=result
        cache[:]=data
        baseline.clear();baseline.update(configuration_values(data))
        for name,v in baseline.items():
            shown=show_config_value(name,v);editors[name].set(shown);readbacks[name].set(shown or '—')
        for i,v in enumerate(data):tree.item(str(i),values=(FIELDS[i],show(i,v)))
        render_fields(dict(enumerate(data)))
        mode_choice.set(modes[data[0]])
        mode_readback.set("PC inhibit: "+("unsupported" if inhibited is None else "active" if inhibited else "released"))
        healthy=True
        fault_ready=bool(inhibited and data[26] and not data[24] and not data[25])
        tune_ready=(c.abi==0x00010004 and inhibited and data[0]==2 and data[24]==0 and data[25]==0 and data[26]==0)
        limit_mode=data[0];limits_ready=(c.abi==0x00010005 and inhibited and data[24]==0 and data[25]==0)
        motion_ready=(c.abi in (0x00010003,0x00010004,0x00010005) and data[0]==2 and data[24]==1 and data[25]==0 and not inhibited and data[26]==0 and all(data[i]==v for i,v in ((7,1),(19,65535),(31,1),(34,0),(35,1),(36,1),(37,1),(39,0))))
        status.set(c.interface+" — live read complete; fields sampled sequentially.")
    def refresh():
        submit(read_full,display_full,"Reading controller…",True)
    def read_monitor():
        data={i:c.query(i) for i in set(variables)|{7,19,25,31,34,35,36,37,39}}
        inhibited=c.exchange(0x8d,[0xfc],4) if c.abi in (0x00010002,0x00010003,0x00010004,0x00010005) else None
        if data[0] not in (0,1,2) or data[24] not in (0,1) or inhibited not in (None,0,1):
            raise IOError("Invalid controller monitor state")
        return data,inhibited,c.encoder_sample(data[0]),c.limit_state(),c.trial_supported(),c.calibration_fault()
    def monitor_done(result):
        nonlocal motion_ready,limits_ready,limit_mode,tuning_supported,tune_ready,fault_ready
        data,inhibited,sample,limits,tuning_supported,cal_fault=result
        fault_ready=bool(inhibited and data[26] and not data[24] and not data[25])
        tune_ready=(tuning_supported and inhibited and data[0]==2 and data[24]==0 and data[25]==0 and data[26]==0)
        render_fields(data);record_trace(sample,data)
        if limits is None and str(limit_tab) in tabs.tabs():tabs.hide(limit_tab)
        elif limits is not None and str(limit_tab) in tabs.tabs():tabs.add(limit_tab,text="Travel limits")
        show_limits(limits);limit_mode=data[0];limits_ready=(c.abi==0x00010005 and inhibited and data[24]==0 and data[25]==0)
        motion_ready=(c.abi in (0x00010003,0x00010004,0x00010005) and data[0]==2 and data[24]==1 and data[25]==0 and not inhibited and data[26]==0 and all(data[i]==v for i,v in ((7,1),(19,65535),(31,1),(34,0),(35,1),(36,1),(37,1),(39,0))))
        if cal_fault:
            motion_ready=tune_ready=False
            move_state.set("Calibration sweep failed — output blocked; recalibrate locally")
        elif data[25]:move_state.set("Native motion active")
        elif move_state.get()=="Native motion active" or move_state.get().startswith("Move accepted:"):move_state.set("Native motion idle — physical position not independently verified")
        mode_readback.set("PC inhibit: "+("unsupported" if inhibited is None else "active" if inhibited else "released"))
    def copy():
        if not cache:return
        root.clipboard_clear();root.clipboard_append(report_text(cache))
        status.set("Last complete diagnostic snapshot copied. Not a live refresh.")
    def stop():
        nonlocal stop_queued
        tune_cancel.set();command_cancel.set()
        if pending is not None:
            stop_queued=True
            status.set("Disable queued after active serial transaction. Use independent power removal for immediate stopping.");return
        stop_queued=False
        def work():
            c.stop_disable()
            return read_full()
        def done(result):
            display_full(result);status.set("Output disabled by controller readback. Independent stop still required.")
        submit(work,done,"Requesting output inhibit…",True)
    def select():
        mode=modes.index(mode_choice.get())
        def work():c.select_mode(mode);return read_full()
        def done(result):
            display_full(result);status.set("Mode readback matched. Output remains inhibited.")
        submit(work,done,"Applying inhibited mode change…")
    def ack_stall():
        if not healthy or pending is not None or not fault_ready:return
        def work():c.acknowledge_stall();return read_full()
        def done(result):
            display_full(result);status.set("Stall acknowledged. Output remains inhibited; correct the cause before enabling.")
        submit(work,done,"Acknowledging native stall…")
    def enable():
        if not healthy or pending is not None:return
        if not messagebox.askyesno("Explicit output enable","Experimental firmware: confirm unloaded, secured motor, current-limited supply and independent power cutoff. Motor may energize or move. Continue?"):return
        command_cancel.clear()
        def work():
            enabled=c.release_inhibit(command_cancel)
            return enabled,read_full()
        def done(result):
            enabled,full=result;display_full(full)
            status.set("Drive enabled (controller readback)." if enabled else "PC inhibit released; drive enable not confirmed. Check physical EN.")
        submit(work,done,"Requesting explicit enable…")
    def apply():
        if not healthy or pending is not None:return
        try:draft=editor_values()
        except ValueError as exc:status.set(str(exc));return
        base=dict(baseline)
        changed=sum(draft[k]!=base.get(k) for k in draft)
        if not changed:status.set("No settings changed.");return
        if not messagebox.askyesno("Persistent configuration","Confirm output disabled and motor motion independently prevented. Apply {} changed settings? Each is verified; no automatic retries.".format(changed)):return
        def work():
            count,data=c.apply_configuration(draft,base)
            inhibited=c.pc_inhibited() if c.abi in (0x00010002,0x00010003,0x00010004,0x00010005) else None
            return count,(data,inhibited)
        def done(result):
            count,full=result;display_full(full)
            status.set("{} changed settings verified. Power-cycle persistence not yet verified.".format(count))
        submit(work,done,"Applying changed settings…")
    def move(direction):
        if not healthy or not motion_ready or pending is not None:return
        try:
            from decimal import Decimal
            angle=abs(Decimal(degrees.get()))*direction
            speed=int(raw_speed.get())
            if not angle.is_finite() or not 0<abs(angle)<=360 or not 1<=speed<=127:raise ValueError()
        except Exception:
            status.set("Enter 0–360 nonzero degrees and raw speed 1–127.");return
        if not messagebox.askyesno("Finite motor move","Experimental hardware. Confirm unloaded secured motor, clearance, current-limited supply and independent cutoff. Send one finite move?"):return
        profile=None
        if c.abi in (0x00010004,0x00010005):
            profile=(curves.index(curve_choice.get()),int(ramp_choice.get()).bit_length()-1)
        command_cancel.clear()
        def work():return c.start_increment(angle,speed,profile,command_cancel)
        def done(count):
            nonlocal motion_ready
            motion_ready=False
            move_state.set("Move accepted: {} commanded pulses. Waiting for native motion state.".format(count))
        submit(work,done,"Sending one finite move…")
    def button(frame,label,fn,side="left"):
        b=ttk.Button(frame,text=label,command=fn);b.pack(side=side,padx=4);controls.append(b)
        return b
    mode_button=button(control,"Apply mode",select)
    enable_button=button(control,"Enable",enable)
    stop_button=button(control,"Disable output",stop,"right")
    ack_button=button(control,"Acknowledge stall",ack_stall)
    reverse_button=button(motion,"Reverse",lambda:move(-1))
    forward_button=button(motion,"Forward",lambda:move(1))
    button(toolbar,"Apply & save changed",apply,"right")
    button(header,"Refresh",refresh,"right")
    button(header,"Copy report",copy,"right")
    def close():
        nonlocal active
        if pending is not None:
            status.set("Serial operation still active. Use the independent stop if needed.");return False
        active=False
        worker.shutdown(wait=False)
        try:c.port.close()
        finally:
            root.destroy()
            if on_close:on_close()
        return True
    def confirm_close():
        if messagebox.askyesno("Disconnect","Closing this connection does not stop motor motion. Continue?"):close()
    ttk.Button(header,text="Disconnect",command=confirm_close).pack(side="right",padx=4)
    def pump():
        nonlocal pending,healthy,last_poll,last_encoder
        if not active:return
        if pending is not None and pending[0].done():
            future,done=pending;pending=None
            try:done(future.result())
            except Exception as exc:
                healthy=False;last_encoder=None;status.set("Controller state unknown: "+str(exc))
                trace_label.set("Link lost — encoder data not live")
                if tune_cancel.is_set() or "Running bounded" in tune_result.get():tune_result.set("Trial stopped or failed. Verify output inhibit and original gains; use independent cutoff if uncertain.")
                for var in variables.values():var.set("—")
                mode_readback.set("PC inhibit: unknown")
            for b in controls:b.configure(state="normal")
            if not healthy or getattr(c,"abi",0) not in (0x00010002,0x00010003,0x00010004,0x00010005):
                mode_button.configure(state="disabled");enable_button.configure(state="disabled")
            if stop_queued:stop()
        ack_button.configure(state='normal' if healthy and fault_ready and pending is None else 'disabled')
        tune_button.configure(state='normal' if healthy and tuning_supported and tune_ready and pending is None else 'disabled')
        use_button.configure(state='normal' if recommendation is not None and pending is None else 'disabled')
        for b in (reverse_button,forward_button):b.configure(state="normal" if healthy and motion_ready and pending is None else "disabled")
        profile_state="readonly" if healthy and motion_ready and pending is None and getattr(c,"abi",0) in (0x00010004,0x00010005) else "disabled"
        curve_box.configure(state=profile_state);ramp_box.configure(state=profile_state)
        for action,b in limit_buttons:
            b.configure(state="normal" if healthy and limits_ready and pending is None and (action==8 or limit_mode in (1,2)) else "disabled")
        if pending is None and healthy and time.monotonic()-last_poll>=1.0:
            last_poll=time.monotonic()
            pending=(worker.submit(read_monitor),monitor_done)
        root.after(40,pump)
    root.factory_close=close
    root.factory_disable=stop
    root.factory_disconnect=confirm_close
    if standalone:root.protocol("WM_DELETE_WINDOW",confirm_close)
    mode_button.configure(state="disabled");enable_button.configure(state="disabled");ack_button.configure(state="disabled")
    reverse_button.configure(state="disabled");forward_button.configure(state="disabled")
    root.after_idle(refresh);root.after(40,pump)
    if standalone:root.mainloop()
    return root

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("port");p.add_argument("--baud",type=int,default=115200)
    p.add_argument("--address",type=lambda s:int(s,0),default=0xe0)
    p.add_argument("--echo",action="store_true");p.add_argument("--dump",action="store_true")
    a=p.parse_args()
    if not 0xe0<=a.address<=0xe9:p.error("Address must be 0xE0–0xE9")
    import serial
    with serial.Serial(a.port,a.baud,timeout=1.0,write_timeout=1.0) as port:
        c=FactoryClient(port,a.address,a.echo)
        if a.dump:print(report_text(c.report()))
        else:gui(c)
if __name__=="__main__":main()
