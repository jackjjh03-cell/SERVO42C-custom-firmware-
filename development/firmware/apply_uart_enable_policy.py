#!/usr/bin/env python3
"""Apply the physical EN policy to UART without weakening software inhibit."""
from pathlib import Path
import sys
from apply_trajectory_research import replace

def apply(root):
    def rep(path,a,b):replace(root,path,a,b)
    src="factory/src/"
    rep(src+"remaining_helpers.c",'''    if(studio_owned && (RAM8(WORK_RAM(WS_STALL_FLAG)) ||
       RAM8(WORK_RAM(WS_MOTION_FEEDBACK)) || !LIVE->protection ||
       (LIVE->control_mode && (RAM8(WORK_RAM(WS_ENCODER_STATUS)) ||
       !RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) ||
       RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))!=1 ||
       RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))!=1))))return 0;
    if (LIVE->control_mode==2)return RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST));''','''    if(studio_owned && !LIVE->protection)return 0;
    if((studio_owned || LIVE->control_mode) && (RAM8(WORK_RAM(WS_STALL_FLAG)) ||
       RAM8(WORK_RAM(WS_MOTION_FEEDBACK)) ||
       (LIVE->control_mode && (RAM8(WORK_RAM(WS_ENCODER_STATUS)) ||
       !RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) ||
       RAM32(WORK_RAM(WS_CALIBRATION_KNOT_VALID))!=0x00010001u))))return 0;
    if (LIVE->control_mode==2 && !RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST)))return 0;''')
    # A settings commit and the local menu callback can both refresh an
    # already-energized UART motor. Do not reset the position/PID reference
    # a second time while the motion and ADC interrupts are running.
    # Retain the full native shutdown path when the effective EN is false.
    rep(src+"control_flow.c",'''    if (read_enable_state()) {
        reset_position_state();''','''    if (read_enable_state()) {
        if(LIVE->control_mode==2 && RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
           (RAM32(0x40000c30u)&RAM32(0x40000d30u)&0x1000u))return;
        reset_position_state();''')
    rep(src+"control_flow.c","extern void studio_cancel_lease(void);","extern void studio_cancel_lease(void),factory_stop(void);")
    rep(src+"control_flow.c",'''        studio_cancel_lease();
    }
}''','''        if(LIVE->control_mode==2 && RAM8(WORK_RAM(WS_UART_MOTION_STATE)))factory_stop();
        else studio_cancel_lease();
    }
}''')
    rep(src+"control_flow.c",'''        if (RAM8(WORK_RAM(WS_RUNTIME_ENABLE_MODE))!=2&&RAM8(WORK_RAM(WS_RUNTIME_CONTROL_MODE))!=2)factory_refresh_mode();''','''        if (LIVE->enable_mode!=2 && read_enable_state()!=RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)))factory_refresh_mode();''')
    # Settings commit disables the GPIO edge fields. Restore them in UART
    # too, before the native refresh applies the effective enable state.
    rep(src+"control_flow.c","    if(studio_owned && LIVE->control_mode!=2)step_input_enable();","    step_input_enable();")
    rep(src+"control_flow.c","    }else if(!studio_owned)step_input_enable();","    }")
    # Selecting an EN setting must not implicitly re-arm a software disarm.
    rep(src+"menu.c",'''    if(v==2 && LIVE->control_mode==2 && studio_local_busy && !studio_owned &&
       !studio_inhibit && !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
       !RAM8(WORK_RAM(WS_UART_MOTION_STATE)) &&
       !RAM16(WORK_RAM(WS_MOTION_FEEDBACK)) &&
       !RAM8(WORK_RAM(WS_ENCODER_STATUS)) && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) &&
       RAM32(WORK_RAM(WS_CALIBRATION_KNOT_VALID))==0x00010001u && LIVE->motion_saved_raw==65535u){
        menu_control_mode(2);
    }
''',"")
    rep(src+"menu.c",'''        factory_commit();
    }
    extern volatile uint8_t magnet_lock,studio_inhibit;
    if (!magnet_lock && !studio_inhibit && LIVE->control_mode==2) {
        RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=1;
        factory_refresh_mode();
    }
    return v;
}
/* preserve the factory mapping''','''        factory_commit();
        extern volatile uint8_t magnet_lock,studio_inhibit;
        if (!magnet_lock && !studio_inhibit && LIVE->control_mode==2) {
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=1;
            factory_refresh_mode();
        }
    }
    return v;
}
/* preserve the factory mapping''')
    rep(src+"commands.c",'''    case 0xFD: if (LIVE->control_mode==2 && !studio_inhibit &&
            (!studio_owned || (op==0xFD && (v&127u) && !MOTION_MODE && !CONTROL_ACTIVE &&
             RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))))) {''','''    case 0xFD: if (LIVE->control_mode==2 && read_enable_state() && RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
            (!studio_owned || (op==0xFD && (v&127u) && !MOTION_MODE && !CONTROL_ACTIVE))) {''')
    rep(src+"commands.c",'''                if(LIVE->protection!=1 || !read_enable_state() ||
                   LIVE->motion_saved_raw!=65535u)break;''','''                if(LIVE->protection!=1 || LIVE->motion_saved_raw!=65535u)break;''')
    # A mode change must not inherit an old UART move. Factory commit has
    # already shut down the outputs before applying the new mode.
    rep(src+"mode_and_position.c",'''    fault_indicator_write(0);
    reset_phase_state();
    if (mode!=2)''','''    extern void factory_stop(void);
    if(RAM8(WORK_RAM(WS_UART_MOTION_STATE)))factory_stop();
    fault_indicator_write(0);
    reset_phase_state();
    if (mode!=2)''')
    # Manual origin return requires live output through the ordinary EN
    # policy in both closed-loop modes. Never temporarily force Hold.
    rep(src+"control_flow.c",'''        if (read_enable_state())return origin_return(0);
        reset_position_state();
        uint8_t save=RAM8(WORK_RAM(WS_RUNTIME_ENABLE_MODE));
        RAM8(WORK_RAM(WS_RUNTIME_ENABLE_MODE))=2;
        RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=1;
        factory_refresh_mode();
        factory_delay_ms(10);
        uint32_t v=origin_return(0);
        RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
        RAM8(WORK_RAM(WS_RUNTIME_ENABLE_MODE))=save;
        factory_refresh_mode();
        return v;''','''        return RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) && read_enable_state() && origin_return(0);''')
    # Cold startup origin is removed by apply_startup_uart_recovery.py.
    rep(src+"application_ui.c",'''    origin_return(1);
    initialize_step_inputs();''','''    if(LIVE->control_mode!=2)origin_return(1);
    initialize_step_inputs();''')
    rep(src+"origin.c","uint32_t origin_return(uint32_t startup) {",'''extern uint32_t read_enable_state(void);
extern void factory_refresh_mode(void);
static uint32_t origin_enabled(void) {
    return RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) && read_enable_state();
}
uint32_t origin_return(uint32_t startup) {''')
    rep(src+"origin.c",'''    for (int32_t i=steps;i>0;i--) {
        uint32_t lo''','''    for (int32_t i=steps;i>0;i--) {
        if(!startup && !origin_enabled())goto cancelled;
        uint32_t lo''')
    rep(src+"origin.c","        int32_t old=err;",'''        if(!startup && !origin_enabled())goto cancelled;
        int32_t old=err;''')
    rep(src+"origin.c",'''    if (magnitude(err)>100) {''','''    if(!startup && !origin_enabled())goto cancelled;
    if (magnitude(err)>100) {''')
    rep(src+"origin.c",'''    fault_indicator_write(0);
    return 1;
}''','''    fault_indicator_write(0);
    return 1;
cancelled:
    factory_refresh_mode();
    return 0;
}''')
    rep("tools/test_sysinfo.py","       expected=0 if inhibited else request if mode==2 else int(en==2 or level==en)","       expected=int(not inhibited and (mode!=2 or request) and (en==2 or level==en))")
    # Standalone FOC and UART both depend on a valid calibrated encoder.
    # A rejected mode entry must remain de-energized on subsequent EN edges.
    anchor=" print('PASS: native OPEN/FOC/UART EN low/high/Hold truth table, inhibit, fault/calibration guards and legacy-enable refusal during PC ownership.')"
    rep("tools/test_sysinfo.py",anchor,anchor+'''
 # Isolated VM, no legacy dispatch callbacks: execute real gate and refresh.
 guard=VM(flash,ins,bytearray(8192),{})
 guard.callbacks[addr('gpio_read_input_bit')]=('EN',lambda v:v.r.__setitem__(0,pin[0]))
 for owned in (0,1):
  for mode in (1,2):
   for en in (0,1,2):
    for offset in (0x620,0x648,0x649,0xb,0x8dc,0x8de):
     guard.ram[:]=bytes(8192)
     guard.ram[owner]=owned;guard.ram[0x735]=mode;guard.ram[0x734]=en
     guard.ram[0x607]=guard.ram[0x737]=guard.ram[0xb]=1
     put(guard.ram,0x8dc,1,2);put(guard.ram,0x8de,1,2)
     pin[0]=int(en==1)
     guard.execute(addr('read_enable_state'));assert guard.r[0]==1,(owned,mode,en)
     guard.ram[offset]=0 if offset in (0xb,0x8dc,0x8de) else 1
     guard.execute(addr('read_enable_state'));assert not guard.r[0],(owned,mode,en,offset)
     guard.execute(addr('factory_refresh_mode'),limit=100000)
     assert not guard.ram[0x5e2]
     assert all(not(guard.mmio.get(g,0)&0x1000) for g in (0x40000c30,0x40000d30))
 print('PASS: standalone and owned FOC/UART cannot energize with invalid calibration or encoder/stall status, for every EN polarity.')''')

    p=root/"tools/test_sysinfo.py"
    text=p.read_text()
    a=text.index(" # Local Hold is an explicit action,")
    b=text.index(" # Repair missing or invalid stored transport values",a)
    text=text[:a]+''' # A local EN selection must not override an explicit software disarm.
 local_busy=syms['studio_local_busy']-BASE
 vm2.ram[syms['studio_storage_fault']-BASE]=0
 vm2.ram[syms['studio_cal_fault']-BASE]=0
 for owned,inhibited,local in ((0,0,1),(0,0,0),(1,1,1),(1,0,1)):
  vm2.ram[owner]=owned;vm2.ram[latch]=1
  vm2.ram[0x607]=vm2.ram[0x13]=0
  refresh_real();verify_off()
  vm2.ram[latch]=inhibited;vm2.ram[local_busy]=local
  vm2.ram[0x735]=2;vm2.ram[0x734]=2;vm2.ram[0x737]=1
  vm2.ram[0x648]=vm2.ram[0x649]=vm2.ram[0x620]=0
  vm2.ram[0xb]=1;put(vm2.ram,0x8dc,1,2);put(vm2.ram,0x8de,1,2)
  put(vm2.ram,0x742,65535,2)
  vm2.r[0]=2;vm2.execute(addr('menu_enable'),limit=100000)
  assert vm2.ram[0x607]==vm2.ram[0x5e2]==0
  assert vm2.ram[latch]==inhibited
 # Execute actual GPIO edge ISR and refresh, with real native rebase.
 vm2.ram[local_busy]=0
 def edge(level):
  vm2.mmio[0x40020d44]=level<<7
  vm2.mmio[0x40020e40]=1<<7
  vm2.execute(addr('enable_input_irq'),limit=100000)
 def drive(want):
  assert vm2.ram[0x5e2]==want
  assert all(bool(vm2.mmio.get(a0,0)&0x1000)==bool(want) for a0 in gates)
 for owned in (0,1):
  for en in (0,1,2):
   vm2.ram[owner]=owned;vm2.ram[latch]=1;vm2.ram[0x607]=0;refresh_real();verify_off()
   vm2.ram[0x735]=2;vm2.ram[0x734]=en;vm2.ram[latch]=0;vm2.ram[0x607]=1
   vm2.mmio[0x40020d44]=1<<7
   refresh_real();drive(int(en in (1,2)))
   if en==2:
    ref=read_rebase(0x690)
    sampled[0]=(ref+512)&65535
    refresh_real();drive(1)
    assert read_rebase(0x690)==ref, 'Repeated enable must preserve the live UART hold reference'
   for level in (0,1,0,1):
    sampled[0]=13000+level*7000
    before=vm2.ram[0x5e2]
    edge(level);want=int(en==2 or level==en);drive(want)
    assert vm2.ram[0x607]==1 and not vm2.ram[latch]
    if want and not before:assert read_rebase(0x690)==sampled[0]
   vm2.ram[latch]=1;vm2.ram[0x607]=0;refresh_real();verify_off()
   edge(0);drive(0);edge(1);drive(0)
   vm2.ram[latch]=0;vm2.ram[0x607]=0
   edge(0);drive(0);edge(1);drive(0)
 # Finite motion cancels on physical disable; reasserting EN rebases.
 vm2.ram[owner]=1;vm2.ram[latch]=0;vm2.ram[0x734]=1;vm2.ram[0x607]=1
 edge(1);drive(1)
 vm2.ram[0x13]=2;put(vm2.ram,0x610,4321,4)
 edge(0);drive(0);assert vm2.ram[0x13]==0 and vm2.ram[0x607]==1
 sampled[0]=34567;edge(1);drive(1)
 assert vm2.ram[0x13]==0 and read_rebase(0x690)==34567
 # Loss of EN during a lease retains the protective inhibit.
 vm2.ram[0x13]=1;put(vm2.ram,syms['studio_lease_left']-BASE,10,2)
 edge(0);drive(0);assert vm2.ram[latch]==1 and vm2.ram[0x13]==0
 edge(1);drive(0)
 vm2.ram[local_busy]=0;vm2.ram[latch]=1;vm2.ram[0x607]=0;refresh_real();verify_off()
 print('PASS: actual UART L/H/Hold EN edges, current-position rebase, finite cancellation, lease cutoff and software inhibit precedence.')
'''+text[b:]
    p.write_text(text)
    anchor=" print('PASS: actual serial mode transitions execute factory mode initialization and persistence in OPEN/FOC/UART, with PWM inhibited.')"
    rep("tools/test_sysinfo.py",anchor,anchor+'''
 # Actual local mode callback, including real settings persistence,
 # factory calibration initialization and GPIO edge re-arm.
 local_pin=[0]
 board.callbacks[addr('gpio_read_input_bit')]=('physical EN',lambda v:v.r.__setitem__(0,local_pin[0]))
 board.ram[owner]=board.ram[latch]=0
 for en in (0,1,2):
  for level in (0,1):
   local_pin[0]=level
   board.r[0]=0;board.execute(addr('menu_control_mode'),limit=500000)
   board.r[0]=en;board.execute(addr('menu_enable'),limit=500000)
   board.r[0]=2;board.execute(addr('menu_control_mode'),limit=500000)
   want=int(en==2 or level==en)
   assert board.ram[0x735]==2 and board.ram[0x607]==1 and board.ram[0x5e2]==want,(en,level)
   assert not board.ram[0x13] and not board.ram[latch]
   assert all(bool(board.mmio.get(a0,0)&0x1000)==bool(want) for a0 in gates)
   assert all(board.mmio.get(a0,0)&128 for a0 in (0x40020d78,0x40020d7c))
 print('PASS: actual local OPEN-to-UART transitions with every physical EN polarity and GPIO edge re-arm.')''')
    anchor=" print('PASS: actual local OPEN-to-UART transitions with every physical EN polarity and GPIO edge re-arm.')"
    rep("tools/test_sysinfo.py",anchor,anchor+'''
 # Run the real origin and refresh code with modeled gates and EN.
 # An early open gate is detected even if the shaft would not have moved.
 for mode in (1,2):
  for en in (0,1,2):
   for level in (0,1):
    for drop in ('none','travel','settle'):
     if drop!='none' and (en==2 or level!=en):continue
     pin=[level];path=[]
     active=en==2 or level==en
     origin=VM(flash,ins,bytearray(8192),{g:0x1000*active for g in gates})
     def show_origin(v):
      path.append('travel')
      if drop=='travel':pin[0]^=1
     def settle_origin(v):
      path.append('settle')
      if drop=='settle':pin[0]^=1
      else:put(v.ram,0x690,101,4)
     origin.callbacks.update({
      addr('gpio_read_input_bit'):('EN',lambda v:v.r.__setitem__(0,pin[0])),
      addr('display_three_lines'):('display',show_origin),
      addr('factory_delay_100us'):('settle',settle_origin)})
     origin.ram[0x734]=en;origin.ram[0x735]=mode;origin.ram[0x737]=1
     origin.ram[0x607]=1;origin.ram[0x5e2]=active;origin.ram[0xb]=1
     put(origin.ram,0x8dc,0x10001,4)
     put(origin.ram,0x5e8,25,2);put(origin.ram,0x654,2500,4)
     origin.ram[0x5f6]=1;put(origin.ram,0x5f8,101,2)
     origin.execute(addr('factory_menu_goto_origin'),limit=100000)
     assert origin.r[0]==int(active and drop=='none'),(mode,en,level,drop)
     assert origin.ram[0x734]==en
     assert path==([] if not active else ['travel'] if drop=='travel' else ['travel','settle'])
     assert origin.ram[0x5e2]==int(active and drop=='none')
     assert all(bool(origin.mmio.get(g,0)&0x1000)==bool(active and drop=='none') for g in gates)
     assert origin.read(BASE+0x680,4)==int(active and drop!='travel')
 print('PASS: native FOC/UART manual origin respects all EN modes and drops gates during travel or settling.')''')

if __name__=="__main__":apply(Path(sys.argv[1]))
