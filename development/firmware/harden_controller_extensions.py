from pathlib import Path
import sys

def apply(root):
 def r(file,old,new):
  p=root/file;s=p.read_text();assert s.count(old)==1,(file,old);p.write_text(s.replace(old,new))
 r('factory/src/commands.c','if(LIVE->control_mode==2)factory_stop();','if(LIVE->control_mode==2){\n                if(MOTION_MODE==1 && studio_owned)studio_abort_lease();else factory_stop();\n            }')
 # Owned F6 with a zero argument is an explicit normal stop, not F7.
 # Old firmware rejects this argument; the host must fail closed if rejected.
 # Standalone factory F6/F7 and explicit inhibit/lease expiry remain unchanged.
 r('factory/src/commands.c','LIVE->control_mode==2 && (v&127u) && studio_lease_ticks',
   'LIVE->control_mode==2 && studio_lease_ticks')
 # A running lease is renewed by a data write only. Never re-enter the
 # native motion start routine or toggle its timer interrupt gate.
 r('factory/src/commands.c','''               LIVE->motion_saved_raw==65535u && (!MOTION_MODE || (MOTION_MODE==1 && studio_lease_left &&
                MOTION_DIR==(v>>7) && MOTION_SPEED==(v&127u)))){
                TIMER_GATE &= ~TIMER_GATE_MASK;
                studio_lease_left=studio_lease_ticks;motion_command(op,v);result=1;
            }''','''               LIVE->motion_saved_raw==65535u && !studio_inhibit && !CONTROL_ACTIVE && LIVE->protection==1){
                if(MOTION_MODE==1){
                    if(studio_lease_left){
                        if(!v){
                            /* Stop advancing the native pulse target without
                             * rebuilding position or reopening power gates.
                             * Leave continuous mode before clearing the lease:
                             * an intervening timer IRQ cannot advance pulses. */
                            MOTION_MODE=0;studio_lease_left=0;
                            factory_stop();result=1;
                        }else if(MOTION_DIR==(v>>7) && MOTION_SPEED==(v&127u)){
                            studio_lease_left=studio_lease_ticks;result=1;
                        }
                    }
                }else if(!MOTION_MODE && (v&127u)){
                    studio_lease_left=studio_lease_ticks;
                    motion_command(op,v);result=1;
                }
            }''')
 # Lease setup is a new explicit authorization. A stopped lease must not
 # reuse a prior authorization, even after a subsequent explicit enable.
 r('factory/src/application_flow.c','studio_lease_left=0;studio_torque_command=0;',
   '''if(studio_torque_command)RAM32(WORK_RAM(WS_CONTROL_OUTPUT))=0;
    studio_lease_ticks=0;studio_lease_left=0;studio_torque_command=0;''')
 r('factory/src/commands.c','studio_owned && LIVE->control_mode==2 && !MOTION_MODE && be16()>=1',
   'studio_owned && LIVE->control_mode==2 && !studio_inhibit && !CONTROL_ACTIVE && LIVE->protection==1 && !MOTION_MODE && be16()>=1')
 # Exercise renewal with a sentinel timer register: only the lease counter
 # may be refreshed. The old implementation would set bit 0x400 here.
 r('tools/test_sysinfo.py',' assert command(0xf6,0x81)==1 and word(left,2)==3\n # Run the native shutdown',
   ''' w.mmio[0x4000580c]=0x120
 assert command(0xf6,0x81)==1 and word(left,2)==3
 assert w.mmio[0x4000580c]==0x120
 # A healthy normal release keeps the drive and the native position loop
 # active, revokes the motion authorization and stops further pulse advance.
 # Earlier command admission tests deliberately stub factory_stop. Execute
 # the actual stop implementation here, including lease cancellation.
 stop_stub=w.callbacks.pop(addr('factory_stop'),None)
 gate_before=[w.mmio.get(a0,0) for a0 in gates]
 assert command(0xf6,0)==1
 assert w.ram[latch]==0 and w.ram[0x607]==w.ram[0x5e2]==1 and w.ram[0x13]==0
 assert word(left,2)==0 and word(syms['studio_lease_ticks']-BASE,2)==0
 assert [w.mmio.get(a0,0) for a0 in gates]==gate_before
 stopped=word(0x10,2)
 w.execute(addr('auxiliary_timer_irq'))
 assert word(0x10,2)==stopped
 assert command(0xf6,0)==0 and command(0xf6,0x81)==0
 # Finite trajectories use F7; no lease is active. Exercise the actual
 # stop routine and timer IRQ rather than a mocked stop.
 w.ram[0x13]=2
 assert command(0xf7,0)==1
 assert w.ram[0x13]==0 and w.ram[latch]==0 and w.ram[0x607]==w.ram[0x5e2]==1
 assert [w.mmio.get(a0,0) for a0 in gates]==gate_before
 stopped=word(0x10,2)
 w.execute(addr('auxiliary_timer_irq'))
 assert word(0x10,2)==stopped
 assert cmd16(0xa0,3)==1 and command(0xf6,0x81)==1
 if stop_stub is not None:w.callbacks[addr('factory_stop')]=stop_stub
 # Run the native shutdown''')
 # The modeled expiry callback must also revoke the start authorization.
 r('tools/test_sysinfo.py','put(v.ram,left,0,2);put(v.ram,torque,0,2)',
   "put(v.ram,left,0,2);put(v.ram,torque,0,2);put(v.ram,syms['studio_lease_ticks']-BASE,0,2)")
 r('tools/test_sysinfo.py',' assert cmd16(0xaa,1001)==0 and cmd16(0xaa,-100)==1',
   ''' assert command(0xf6,0x81)==0 and cmd16(0xaa,-100)==0
 w.ram[0x737]=0
 assert cmd16(0xa0,3)==0
 w.ram[0x737]=1
 assert cmd16(0xa0,3)==1
 w.ram[0x737]=0
 assert command(0xf6,0x81)==0 and cmd16(0xaa,-100)==0
 w.ram[0x737]=1
 assert cmd16(0xaa,1001)==0 and cmd16(0xaa,-100)==1''')
 # Make pending calibration progress reset atomically at admission.
 r('factory/src/commands.c','extern volatile uint8_t studio_cal_state;', 'extern volatile uint8_t studio_cal_state;\nextern volatile uint16_t studio_cal_progress;')
 r('factory/src/commands.c','studio_local_busy=1;studio_cal_state=1;result=1;', 'studio_local_busy=1;studio_cal_progress=0;studio_cal_state=1;result=1;')
 # On a native stall, do not admit a fresh experimental torque command.
 r('factory/src/commands.c','studio_owned && LIVE->control_mode==2 && !MOTION_MODE && !studio_trial_active &&',
   'studio_owned && LIVE->control_mode==2 && !studio_inhibit && !CONTROL_ACTIVE && LIVE->protection==1 && !MOTION_MODE && !studio_trial_active &&')
 r('factory/src/motion_controller.c','        if(studio_torque_command && mode==2){','''        if(studio_torque_command && mode==2){
            /* Do not fall through to position PID after a torque fault. */
            if(FEEDBACK->stalled || LIVE->protection!=1){
                CONTROL_OUTPUT=0;studio_abort_lease();
                RAM32(0x40005814u)=0xfeu;return;
            }''')
 # Torque demand is a restricted bench command. Fault protection still
 # applies; excessive encoder movement per motion tick stops the command.
 r('factory/src/motion_controller.c','extern volatile int16_t studio_torque_command;','extern volatile int16_t studio_torque_command;\nextern void studio_abort_lease(void);')
 r('factory/src/motion_controller.c','        POSITION->previous_encoder=POSITION->encoder;', '''        if(studio_torque_command && mode==2 && abs_word((uint32_t)(POSITION->encoder-POSITION->previous_encoder))>512u){
            CONTROL_OUTPUT=0;studio_abort_lease();RAM32(0x40005814u)=0xfeu;return;
        }
        POSITION->previous_encoder=POSITION->encoder;''')
 # Don't change the historical parity vectors when this new feature is off.
 r('factory/src/application_flow.c','if(studio_lease_left || studio_torque_command){','if(studio_lease_left || studio_torque_command || (studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE))==1)){')
 r('tools/test_sysinfo.py',' end=word(0x10,2);assert word(left,2)==0\n w.execute(addr(\'auxiliary_timer_irq\'));assert expired==[1] and word(0x10,2)==end and w.ram[latch]==1',' end_pulse=word(0x10,2);assert word(left,2)==0\n w.execute(addr(\'auxiliary_timer_irq\'));assert expired==[1] and word(0x10,2)==end_pulse and w.ram[latch]==1')
 r('tools/test_sysinfo.py'," print('PASS: native leased velocity/jog, bounded raw torque admission, conflicting-write rejection and calibration knot read.')",''' # Real lease cutoff, not just the admission and ISR callback test.
 cutoff=VM(flash,ins,bytearray(8192),{},callbacks={})
 cutoff.ram[owner]=1;cutoff.ram[0x735]=2;cutoff.ram[0x13]=1;cutoff.ram[0x607]=cutoff.ram[0x5e2]=1
 put(cutoff.ram,left,3,2);put(cutoff.ram,torque,100,2)
 put(cutoff.ram,syms['studio_lease_ticks']-BASE,3,2)
 put(cutoff.ram,0x6dc,100,4)
 for a0 in gates:cutoff.mmio[a0]=0x1000
 for a0 in compares:cutoff.mmio[a0]=100
 cutoff.execute(addr('studio_abort_lease'),limit=100000)
 assert cutoff.ram[latch]==1 and cutoff.ram[0x5e2]==cutoff.ram[0x607]==cutoff.ram[0x13]==0
 assert all(not(cutoff.mmio.get(a0,0)&0x1000) for a0 in gates)
 assert all((cutoff.mmio.get(a0,0)&65535)==1200 for a0 in compares)
 assert not int.from_bytes(cutoff.ram[left:left+2],'little') and not int.from_bytes(cutoff.ram[torque:torque+2],'little')
 assert not int.from_bytes(cutoff.ram[syms['studio_lease_ticks']-BASE:syms['studio_lease_ticks']-BASE+2],'little')
 assert not int.from_bytes(cutoff.ram[0x6dc:0x6e0],'little')
 print('PASS: native leased velocity/jog, bounded raw torque admission, conflicting-write rejection, calibration knot read and actual gate shutdown.')''')
 # A failed/cancelled sweep can leave the working knot array incomplete
 # even though the previous flash markers are still valid. Do not expose
 # that scratch array as a committed calibration. Read the original flash
 # records only, after native validity/fault checks. The factory loader
 # and the knot/LUT generation paths remain untouched.
 r('factory/src/commands.c','''        if(!MOTION_MODE && LIVE->control_mode && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) && be16()<200){
            result=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2u*be16());n=4;
        }''','''        n=4;result=0xffffffffu;
        if(!MOTION_MODE && LIVE->control_mode && !studio_hard_fault() &&
           RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) && RAM16(CALIBRATION_KNOT_VALID)==1 &&
           RAM16(CALIBRATION_LUT_VALID)==1 && be16()<200){
            result=RAM16(CALIBRATION_KNOT_PAGE+2u*be16());
        }''')
 r('factory/src/commands.c','extern uint32_t read_enable_state(void);','extern uint32_t read_enable_state(void),studio_hard_fault(void);')
 # Real committed-data test: flash has a different sample from the RAM
 # scratch array, so an accidental return to the RAM read fails.
 r('tools/test_sysinfo.py',""" put(w.ram,0x748+2*199,12345,2)
 cmd16(0xab,199)
 assert int.from_bytes(bytes(w.ram[0x6b5:0x6b9][::-1]),'big')==12345""",""" put(w.ram,0x748+2*199,11111,2)
 original_flash=w.flash
 committed_flash=bytearray(w.flash)
 put(committed_flash,0x7e00+2*199,12345,2)
 put(committed_flash,0x7f94,1,2);put(committed_flash,0x7f96,1,2)
 w.flash=bytes(committed_flash)
 def read_knot(index):
  cmd16(0xab,index)
  return int.from_bytes(bytes(w.ram[0x6b5:0x6b9][::-1]),'big')
 assert read_knot(199)==12345
 assert read_knot(200)==0xffffffff
 w.ram[syms['studio_cal_fault']-BASE]=1
 assert read_knot(199)==0xffffffff
 w.ram[syms['studio_cal_fault']-BASE]=0
 w.ram[syms['studio_storage_fault']-BASE]=1
 assert read_knot(199)==0xffffffff
 w.ram[syms['studio_storage_fault']-BASE]=0
 put(committed_flash,0x7f96,0xffff,2);w.flash=bytes(committed_flash)
 assert read_knot(199)==0xffffffff
 w.flash=original_flash
 print('PASS: calibration reads committed factory flash only; invalid marker, sweep fault and storage fault are rejected.')""")
 # Retain two existing native callback boundaries for complete sweep tests.
 r('tools/test_sysinfo.py'," print('PASS: remote calibration queues the native foreground sweep, blocks conflicting commands, cancels before start and never releases ordinary output inhibit.')", """ print('PASS: remote calibration queues the native foreground sweep, blocks conflicting commands, cancels before start and never releases ordinary output inhibit.')
 # Execute the actual compiled calibration entry, native phase stepping,
 # averaging and restoration. Script only the encoder mean at the
 # original sampling boundary and intercept the flash commit boundary.
 # The native generator/flash primitives have their own compiled checks.
 def sweep_case(geometry,direction,offset,remote,cancel_at=None,duplicate=False):
  ram=bytearray(8192)
  put(ram,0x5e8,geometry,2);put(ram,0x72c,32,2);put(ram,0x5f0,538,2)
  ram[0x735]=1;ram[0x737]=1
  ram[owner]=ram[latch]=int(remote);ram[cs]=2 if remote else 0
  ram[busy]=1
  forward=[(offset+direction*(i*16384//200))%16384 for i in range(200)]
  reverse=[(forward[i]+2)%16384 for i in range(199,-1,-1)]
  if duplicate:forward[1]=forward[0];reverse[-2]=reverse[-1]
  samples=forward+reverse
  phase=[];commits=[];sample_count=[0]
  def mean(v):
   assert v.r[0]==102 and sample_count[0]<400
   assert v.ram[0x72c:0x72e]==bytes((16,0))
   v.r[0]=samples[sample_count[0]];sample_count[0]+=1
   if sample_count[0]==cancel_at:
    v.ram[cs]=3;v.ram[latch]=1
    for a0 in gates:v.mmio[a0]=0
  def delay(v):
   if v.r[0]==50:
    phase.append(int.from_bytes(v.ram[0x600:0x604],'little'))
    assert int.from_bytes(v.ram[0x6c2:0x6c4],'little')==phase[-1]&1023
    assert int.from_bytes(v.ram[0x6d8:0x6dc],'little')==3000
  def commit(v):
   assert all(not(v.mmio.get(a0,0)&0x1000) for a0 in gates)
   commits.append([int.from_bytes(v.ram[0x748+2*i:0x74a+2*i],'little') for i in range(200)])
  cb={addr('encoder_trimmed_mean'):('encoder mean',mean),
      addr('factory_delay_ms'):('delay',delay),
      addr('calibration_record_bounds'):('commit',commit),
      addr('display_three_lines'):('display',lambda v:None),
      addr('fault_indicator_write'):('fault',lambda v:None),
      addr('factory_resume_control'):('resume',lambda v:None)}
  class CalibrationOrderVM(FaultVM):
   def write(self,a,n,v):
    if a in (BASE+0x72c,BASE+0x5f0):
     assert all(not(self.mmio.get(g,0)&0x1000) for g in gates), 'temporary settings changed with active PWM'
     assert not self.ram[0x5e2], 'temporary settings changed with active control'
    return super().write(a,n,v)
  # Exercise local calibration starting with an energized closed-loop FOC drive.
  if not remote:ram[0x5e2]=1
  vm=CalibrationOrderVM(flash,ins,ram,{g:0x1000 for g in gates} if not remote else {},callbacks=cb)
  vm.r[0]=255;vm.execute(addr('factory_calibrate'),limit=500000)
  assert vm.ram[0x72c:0x72e]==bytes((32,0)) and vm.ram[0x5f0:0x5f2]==bytes((26,2))
  assert not vm.ram[0x5e2] and all(not(vm.mmio.get(a0,0)&0x1000) for a0 in gates)
  if cancel_at is not None or duplicate:
   assert vm.r[0]==0 and not commits
   assert vm.ram[syms['studio_cal_fault']-BASE]==1
   if cancel_at is not None:assert sample_count[0]==cancel_at
  else:
   assert vm.r[0]==1 and sample_count[0]==400
   assert commits==[[(x+1)%16384 for x in forward]]
   steps=200*(4 if geometry==50 else 2)
   assert phase==[i*128 for i in range(1,steps+1)]+[i*128 for i in range(steps-1,-1,-1)]
   assert int.from_bytes(vm.ram[syms['studio_cal_progress']-BASE:syms['studio_cal_progress']-BASE+2],'little')==400
  assert vm.ram[latch]==int(remote)
 for geometry in (25,50):
  for direction in (-1,1):
   for remote in (False,True):sweep_case(geometry,direction,16380,remote)
 sweep_case(50,1,16380,True,cancel_at=17)
 sweep_case(25,-1,1234,True,cancel_at=217)
 sweep_case(50,1,1234,True,duplicate=True)
 print('PASS: complete native local/remote calibration phase order, 400 scripted samples, wrap averaging, settings restoration and precommit cancellation.')""")
 # PC ownership is a firmware-side boundary, not only a disabled Tk button.
 # Do not allow legacy persistent setters, origin, reset, or blocking
 # calibration to bypass verified inhibit. Standalone factory behavior
 # remains unchanged until an explicit Studio takeover.
 r('factory/src/commands.c','    if(studio_owned && MOTION_MODE==1 &&',
   '''    if(studio_owned && (op==0x80 || op==0x82 || (op==0x8a && !v) ||
       op==0x3f || op==0x91 || op==0x94 ||
       (((op>=0x81 && op<=0x8c) || (op>=0x90 && op<=0x93) || (op>=0xa1 && op<=0xa5)) &&
        (!studio_inhibit || MOTION_MODE || RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)))))){
        reply(0,1);return;
    }
    if(studio_owned && MOTION_MODE==1 &&''')
 r('factory/src/menu_navigation.c','if(studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE))==1)',
   'if(studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE)))')
 r('tools/test_sysinfo.py'," print('PASS: calibration reads committed factory flash only; invalid marker, sweep fault and storage fault are rejected.')",
   """ print('PASS: calibration reads committed factory flash only; invalid marker, sweep fault and storage fault are rejected.')
 # Actual dispatch rejects legacy bypasses for all modes and both finite
 # and continuous motion. No mocked settings callback is invoked.
 saved_ram=bytes(w.ram)
 w.ram[owner]=1;w.ram[syms['studio_local_busy']-BASE]=0
 w.ram[cs]=0
 for mode in (0,1,2):
  w.ram[0x735]=mode
  for motion in (0,1,2):
   w.ram[0x13]=motion;w.ram[0x5e2]=1;w.ram[latch]=0
   for op,arg in ((0x80,0),(0x81,0),(0x82,0),(0x83,1),(0x84,16),(0x85,0),(0x86,0),(0x87,0),(0x88,0),(0x89,0),(0x8a,1),(0x8b,1),(0x8c,1),(0x90,1),(0x91,0),(0x92,1),(0x93,1),(0x94,0),(0x3f,0)):
    assert command(op,arg)==0,(mode,motion,op)
   for op in range(0xa1,0xa6):assert cmd16(op,123)==0,(mode,motion,op)
   assert w.ram[0x735]==mode and w.ram[0x13]==motion
  w.ram[0x13]=0;w.ram[0x5e2]=0;w.ram[latch]=1
  for op,arg in ((0x80,0),(0x82,0),(0x8a,0),(0x8a,7),(0x8b,10),(0x3f,0),(0x91,0),(0x94,0)):
   assert command(op,arg)==0
 w.ram[:]=saved_ram
 print('PASS: PC-owned native firmware refuses legacy persistent/endpoint/motion bypasses in every operating mode.')""")

 # Finite position admission must independently require the same native
 # protection, calibration and enable conditions as leased motion.
 r('factory/src/commands.c','''            if(studio_owned){
                uint32_t count=((uint32_t)UART->rx[3]<<24)''',
   '''            if(studio_owned){
                if(LIVE->protection!=1 || !read_enable_state() ||
                   LIVE->motion_saved_raw!=65535u)break;
                uint32_t count=((uint32_t)UART->rx[3]<<24)''')
 # Existing compiled finite motion tests use a model drive flag. Exercise
 # a stale drive flag with actual failed native readiness, then restore it.
 r('tools/test_sysinfo.py',' assert finite(True,17)==1\n w.ram[0x649]=1',
   ''' saved=bytes(w.ram)
 for offset,value in ((0x737,0),(0x607,0),(0xb,0),(0x649,1),(0x648,2),(0x620,4)):
  w.ram[:]=saved;w.ram[offset]=value
  assert finite(True,17)==0 and w.ram[0x13]==0,(offset,value)
 w.ram[:]=saved;put(w.ram,0x742,123,2)
 assert finite(True,17)==0 and w.ram[0x13]==0
 w.ram[:]=saved
 print('PASS: native finite moves independently require protection, enable, calibration, idle and no saved motion.')
 assert finite(True,17)==1
 w.ram[0x649]=1''')

 # The native alternate-microsteps shortcut only changes RAM and skips
 # derived pulse-scale calculation. Keep it for standalone legacy
 # clients, but use the same factory persistent transaction as the
 # menu for a Studio-owned setting. Do not introduce a new record.
 r('factory/src/commands.c','''    unsigned steps=v?v:256u;
    unsigned index=0;''','''    unsigned steps=v?v:256u;
    if(studio_owned){
        unsigned alt=(steps&(steps-1u))?steps:0;
        if(LIVE->microsteps!=steps || LIVE->alternate_microsteps!=alt){
            copy_runtime_settings();
            RECORD->runtime.microsteps=(uint16_t)steps;
            RECORD->runtime.alternate_microsteps=(uint16_t)alt;
            factory_commit();
        }
        return;
    }
    unsigned index=0;''')
 r('tools/test_sysinfo.py'," print('PASS: PC-owned native firmware refuses legacy persistent/endpoint/motion bypasses in every operating mode.')",
   """ print('PASS: PC-owned native firmware refuses legacy persistent/endpoint/motion bypasses in every operating mode.')
 # Execute complete serial RX/TX, native menu callbacks, settings record
 # commit, low-level flash primitives and fresh-boot reload. The upstream
 # FlashVM models NOR storage, not physical write timing. Keep the motor
 # chain unpowered (native timer gate bit zero).
 def settings_board(mode,owned):
  image=bytearray(flash);image[0x7c00:0x7e00]=b'\\xff'*512
  v=FlashVM(image,ins,bytearray(8192),{0x4000580c:0,0x40000004:1})
  v.execute(addr('initialize_factory_data'))
  v.execute(addr('load_or_initialize_settings'))
  v.execute(addr('studio_uart_defaults'))
  v.ram[0x735]=mode;v.ram[owner]=v.ram[latch]=owned
  return v
 def setting_packet(v,op,args,bad=False):
  address=v.read(BASE+0x740,2)
  body=bytes((address,op,*args))
  for byte in body+bytes(((sum(body)+int(bad))&255,)):
   v.mmio[0x40000010]=1;v.mmio[0x40000000]=byte
   v.execute(addr('uart0_irq'),limit=500000)
  if bad:
   assert not v.ram[0x6a9]
   return None
  reply=[v.mmio[0x40000000]&255]
  for _ in range(2):
   v.mmio[0x40000010]=2;v.execute(addr('uart0_irq'))
   reply.append(v.mmio[0x40000000]&255)
  v.mmio[0x40000010]=2;v.execute(addr('uart0_irq'))
  # Factory reply follows the current (possibly newly committed) address.
  assert reply[0]==v.read(BASE+0x740,2) and reply[2]==(sum(reply[:2])&255),reply
  return reply[1]
 for mode in (0,1,2):
  for owned in (0,1):
   board=settings_board(mode,owned)
   # Native current, EN, microsteps and PID gain commands are retained.
   # Choose values different from factory defaults.
   for op,args,offset,width,want in (
    (0x83,[3],0x5e4,2,600),(0x85,[2],0x734,1,2),
    (0x84,[32],0x72c,2,32),(0x87,[1],0x736,1,1),(0xa1,[7,208],0x5ea,2,2000)):
    before=bytes(board.flash);initial=board.read(BASE+offset,width)
    assert setting_packet(board,op,args,True) is None
    assert bytes(board.flash)==before and board.read(BASE+offset,width)==initial
    assert setting_packet(board,op,args)==1,(mode,owned,op)
    assert board.read(BASE+offset,width)==want,(mode,owned,op,board.read(BASE+offset,width))
    reload=FlashVM(board.flash,ins,bytearray(8192),{})
    reload.execute(addr('load_or_initialize_settings'))
    assert reload.read(BASE+offset,width)==want,(mode,owned,op)
    assert reload.ram[0x735]==mode
    assert not board.ram[0x5e2]
    assert board.flash[:0x7c00]==before[:0x7c00] and board.flash[0x7e00:]==before[0x7e00:]
   # Check changed native transport values through actual dispatch/commit
   # and reload, not just the no-change acknowledgement test.
   board.callbacks[addr('peripheral_clock_frequency')]=('clock',lambda v:v.r.__setitem__(0,48000000))
   for op,arg,offset,width,want in ((0x8a,2,0x73c,4,19200),(0x8b,9,0x740,2,0xe9)):
    before=bytes(board.flash)
    assert setting_packet(board,op,[arg])==1,(mode,owned,op)
    assert board.read(BASE+offset,width)==want
    reload=FlashVM(board.flash,ins,bytearray(8192),{})
    reload.execute(addr('load_or_initialize_settings'))
    assert reload.read(BASE+offset,width)==want and reload.ram[0x735]==mode
    assert not board.ram[0x5e2] and board.ram[latch]==owned
    assert board.flash[:0x7c00]==before[:0x7c00] and board.flash[0x7e00:]==before[0x7e00:]
   assert board.mmio[0x40000018]==48000000//(19200*8)
   if owned:
    assert setting_packet(board,0x84,[37])==1
    # Onboard selection retains the alternate custom value.
    board.r[0]=4;board.execute(addr('menu_microsteps'),limit=500000)
    assert board.read(BASE+0x72c,2)==16
    assert board.read(BASE+0x72e,2)==37
    assert setting_packet(board,0x84,[37])==1
    assert board.read(BASE+0x654,4)==(8192+37//2)//37
    reload=FlashVM(board.flash,ins,bytearray(8192),{})
    reload.execute(addr('load_or_initialize_settings'))
    assert reload.read(BASE+0x72c,2)==37
    assert setting_packet(board,0x84,[0])==1
    assert board.read(BASE+0x72c,2)==256
    count=len(board.operations)
    assert setting_packet(board,0x84,[0])==1 and len(board.operations)==count
    reload=FlashVM(board.flash,ins,bytearray(8192),{})
    reload.execute(addr('load_or_initialize_settings'))
    assert reload.read(BASE+0x72c,2)==256 and reload.read(BASE+0x72e,2)==0
 print('PASS: native serial settings persist and reload in every mode, both standalone and Studio-owned; alternate microsteps and derived scale verified.')
 # Unlike the settings-only fixtures above, keep the native motion tick
 # running (bit 0 set). This executes the real factory mode application,
 # calibration loading, settings commit and resume through UART.
 class ModeBoard(FlashVM):
  def read(self,a,n):
   if a==0x40000808:return 6
   if a==0x4000080c:return 4  # nonzero encoder status, no fault bit
   return super().read(a,n)
 def factory_calibration_values(knots):
  # Independently evaluate the factory's first matching interval and its
  # quotient. The loader instead checks the quotient by its remainder.
  values=[None]*16384;minimum=min(knots)
  for i,(a,b) in enumerate(zip(knots,knots[1:]+knots[:1])):
   if abs(a-b)>8192:
    if a<b:a+=16384
    else:b+=16384
   y0=(i*8192+12)//25;y1=((i+1)*8192+12)//25;dx=b-a
   for x in range(min(a,b),max(a,b)+1):
    raw=x&16383
    if raw+(16384 if raw<minimum else 0)==x and values[raw] is None:
     values[raw]=(((y1-y0)*(x-a)+(dx>>1))//dx+y0)&65535
  assert None not in values
  return values
 def calibration_fixture(image,knots):
  for i,knot in enumerate(knots):put(image,0x7e00+2*i,knot,2)
  put(image,0x7f90,max(knots),2);put(image,0x7f92,min(knots),2)
  put(image,0x7f94,1,2);put(image,0x7f96,1,2)
  for i,value in enumerate(factory_calibration_values(knots)):put(image,0x8000+2*i,value,2)
 configured=settings_board(0,0)
 assert setting_packet(configured,0x85,[2])==1
 image=bytearray(configured.flash)
 calibration_fixture(image,[i*16384//200 for i in range(200)])
 board=ModeBoard(image,ins,bytearray(8192),{0x4000580c:0x401,0x40000004:1})
 board.execute(addr('initialize_factory_data'))
 board.execute(addr('load_or_initialize_settings'))
 board.execute(addr('studio_uart_defaults'))
 board.callbacks[addr('encoder_trimmed_mean')]=('stationary encoder',lambda v:v.r.__setitem__(0,1024))
 board.callbacks[addr('gpio_read_input_bit')]=('inactive EN',lambda v:v.r.__setitem__(0,1))
 board.ram[owner]=board.ram[latch]=1
 board.ram[0x735]=0
 for mode in (1,2,0,2,1,0):
  before=bytes(board.flash)
  assert setting_packet(board,0x8e,[mode+1])==1,mode
  assert board.ram[0x735]==mode and board.ram[latch]==1
  assert not board.ram[0x648] and not board.ram[0x5e2] and not board.ram[0x607] and not board.ram[0x13]
  assert all(not(board.mmio.get(a0,0)&0x1000) for a0 in gates)
  assert board.ram[0x6c0]==int(mode!=0),mode
  if mode:assert board.ram[0xb]==1 and board.read(BASE+0x8dc,4)==0x10001
  reload=FlashVM(board.flash,ins,bytearray(8192),{})
  reload.execute(addr('load_or_initialize_settings'))
  assert reload.ram[0x735]==mode
  assert board.flash[:0x7c00]==before[:0x7c00] and board.flash[0x7e00:]==before[0x7e00:]
 print('PASS: actual serial mode transitions execute factory mode initialization and persistence in OPEN/FOC/UART, with PWM inhibited.')""")

if __name__=='__main__':apply(Path(sys.argv[1]))
