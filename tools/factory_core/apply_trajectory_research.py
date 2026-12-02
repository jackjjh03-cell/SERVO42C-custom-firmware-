"""Experimental ABI 4 overlay. Not used by the production factory publisher."""
from pathlib import Path
import sys
from apply_studio_interface import apply

def replace(root,relative,old,new):
    p=root/relative
    body=p.read_text(encoding="utf-8")
    if body.count(old)!=1:raise RuntimeError("Unexpected factory source: "+relative+" / "+old[:80])
    p.write_text(body.replace(old,new,1),encoding="utf-8")

def apply_experimental(root, include_limits=True):
    apply(root)
    src="factory/src/"
    # Extend the ABI only for this separately built research image.
    replace(root,src+"sysinfo.c","    if(index==0xfdu)return 0x00010003u;",
        """    if(index==0xfdu)return 0x00010004u;
    if(index==0xf9u){
        extern volatile uint16_t studio_profile_config;
        return studio_profile_config;
    }""")
    replace(root,src+"sysinfo.c",'text(rows[2],"Core ABI3");','text(rows[2],"Core ABI4");')
    replace(root,src+"commands.c","extern volatile uint8_t studio_inhibit,studio_owned;",
        """extern volatile uint8_t studio_inhibit,studio_owned;
extern volatile uint16_t studio_profile_config;
extern uint32_t studio_prepare_move(uint32_t count, uint8_t rate);""")
    replace(root,src+"commands.c","    case 0xA1: GAINS->kp=be16();",
        """    case 0xA6: {
        uint16_t config=be16();
        if(studio_owned && !MOTION_MODE && (config>>8)<=2 && (config&255u)<=12){
            studio_profile_config=config;
            result=1;
        }
        break;
    }
    case 0xA1: GAINS->kp=be16();""")
    replace(root,src+"commands.c","            motion_command(op, v);",
        """            if(studio_owned){
                uint32_t count=((uint32_t)UART->rx[3]<<24)|((uint32_t)UART->rx[4]<<16)|
                    ((uint32_t)UART->rx[5]<<8)|UART->rx[6];
                if(!studio_prepare_move(count,(uint8_t)(v&127u)))break;
            }
            motion_command(op, v);""")
    replace(root,src+"auxiliary_timer.c","extern volatile uint8_t studio_owned;",
        """extern volatile uint8_t studio_owned,studio_inhibit;
#include "factory_profile.h"
extern FactoryProfile studio_profile;
extern volatile uint32_t studio_constant_left;""")
    replace(root,src+"auxiliary_timer.c","        if (RAM8(state)==2 && pair(actual)==pair(target)) {",
        """        if (RAM8(state)==2 && pair(actual)==pair(target) &&
            (!studio_owned || (!studio_constant_left &&
             (!studio_profile.denominator || factory_profile_done(&studio_profile))))) {""")
    replace(root,src+"auxiliary_timer.c","            else if (mode==2 && pair(actual)!=pair(target)) {",
        """            else if (mode==2 && (pair(actual)!=pair(target) ||
                    (studio_owned && (studio_constant_left ||
                     (studio_profile.denominator && !factory_profile_done(&studio_profile)))))) {""")
    replace(root,src+"auxiliary_timer.c","            if (mode==1) {",
        """            if(studio_owned && mode &&
                (studio_inhibit || !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) ||
                 RAM8(WORK_RAM(WS_STALL_FLAG)))){
                /* Do not advance the command after a native fault/disable. */
                studio_inhibit=1;
                RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
                RAM8(state)=0;
                studio_profile.denominator=0;
                studio_constant_left=0;
            }
            else if (mode==1) {""")
    replace(root,src+"auxiliary_timer.c",
        "                uint16_t n=RAM16(step);\n                if (RAM8(direction)) {",
        """                if(studio_owned && studio_profile.denominator){
                    /* Independent exact pulse total. Do not compensate for
                     * a delayed motion ISR by emitting extra pulses. */
                    uint16_t n=factory_profile_step(&studio_profile);
                    if(RAM8(direction))RAM16(position)+=n;
                    else RAM16(position)-=n;
                }else if(studio_owned){
                    /* Constant speed has the same exact emitted-pulse
                     * accounting as a shaped profile. The motion ISR may
                     * not have consumed the previous timer increment yet. */
                    uint16_t n=RAM16(step);
                    if(studio_constant_left<n)n=(uint16_t)studio_constant_left;
                    studio_constant_left-=n;
                    if(RAM8(direction))RAM16(position)+=n;
                    else RAM16(position)-=n;
                }else{
                uint16_t n=RAM16(step);
                if (RAM8(direction)) {""")
    replace(root,src+"auxiliary_timer.c",
        "                    else RAM16(position)-=(uint16_t)(a-t);\n                }\n            }",
        """                    else RAM16(position)-=(uint16_t)(a-t);
                }
                }
            }""")
    source=Path(__file__).resolve().parent
    (root/"factory/include/factory_profile.h").write_bytes((source/"factory_profile.h").read_bytes())
    module=(source/"factory_profile.c").read_text(encoding="utf-8")
    if not include_limits:
        start=module.index("static uint32_t divide(")
        end=module.index("uint8_t factory_profile_begin",start)
        module=module[:start]+"extern uint32_t factory_divide(uint32_t,uint32_t);\n"+module[end:]
        module=module.replace("=divide(count+rate-1u,rate)","=factory_divide(count+rate-1u,rate)")
    (root/"factory/src/factory_profile.c").write_text(module+"""
volatile uint16_t studio_profile_config;
FactoryProfile studio_profile;
volatile uint32_t studio_constant_left;
uint32_t studio_prepare_move(uint32_t count,uint8_t rate){
    studio_profile.denominator=0;
    studio_constant_left=0;
    if(!count || count>102400u || !rate || rate>127u)return 0;
    uint16_t config=studio_profile_config;
    if(!(config>>8)){studio_constant_left=count;return 1;}
    return factory_profile_begin(&studio_profile,count,rate,
                                 (uint8_t)(config>>8),(uint8_t)config);
}
""",encoding="utf-8")
    replace(root,"tools/test_sysinfo.py","  if idx==0xfd:want=0x00010003",
        """  if idx==0xfd:want=0x00010004
  if idx==0xf9:
   o=syms['studio_profile_config']-BASE
   want=int.from_bytes(w.ram[o:o+2],'little')""")
    anchor=" print('PASS: factory-core native finite dispatch, signed target/pulse wrap, end clipping and legacy/Studio completion behavior.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Profile scheduling through real dispatcher and auxiliary timer.
 w.ram[owner]=1;w.ram[latch]=0;w.ram[0x5e2]=1;w.ram[0x649]=0
 def configure_profile(curve,shift):
  w.ram[0x6a8:0x6bc]=bytes(20)
  frame=bytes((0xe0,0xa6,curve,shift))
  w.ram[0x6ab:0x6b0]=frame+bytes((sum(frame)&255,))
  w.execute(addr('uart_dispatch'))
  return w.ram[0x6b5]
 for curve in (1,2):
  for direction in (False,True):
   assert configure_profile(curve,3)==1
   start=100;set_position(start);put(w.ram,0x64a,start,2)
   assert finite(direction,0)==0
   assert finite(direction,102401)==0
   assert finite(direction,17,3)==1
   assert configure_profile(0,0)==0 # active profile cannot be changed
   total=0;last=start
   for tick in range(100):
    w.execute(addr('auxiliary_timer_irq'),limit=100000)
    counter=word(0x10,2)
    delta=(counter-last)&65535
    if not direction:delta=(-delta)&65535
    assert delta<=3
    total+=delta;assert total<=17
    last=counter;set_position(start+(total if direction else -total))
    if not w.ram[0x13]:break
   assert total==17 and w.ram[0x13]==0
 # Delay the native motion IRQ deliberately: the timer must not emit
 # extra pulses while the consumed position is still stale.
 for direction in (False,True):
  assert configure_profile(0,0)==1
  start=65534 if direction else 1
  set_position(start);put(w.ram,0x64a,start,2)
  assert finite(direction,5,3)==1
  last=word(0x10,2);total=0
  for tick in range(6):
   w.execute(addr('auxiliary_timer_irq'),limit=100000)
   counter=word(0x10,2);delta=(counter-last)&65535
   if not direction:delta=(-delta)&65535
   assert delta==(3 if tick==0 else 2 if tick==1 else 0)
   total+=delta;last=counter
   assert w.ram[0x13]==2
  assert total==5
  set_position(start+(5 if direction else -5))
  for _ in range(50):w.execute(addr('auxiliary_timer_irq'),limit=100000)
  assert w.ram[0x13]==0
 # Sparse shaped moves can reach their last nonzero pulse before the
 # scheduled end. Completion must wait for the remaining zero ticks.
 assert configure_profile(1,8)==1
 set_position(100);put(w.ram,0x64a,100,2)
 assert finite(True,1,1)==1
 for tick in range(512):
  w.execute(addr('auxiliary_timer_irq'),limit=100000)
  set_position(100+((word(0x10,2)-100)&65535))
  assert w.ram[0x13]==2
 assert word(0x10,2)==101
 for _ in range(50):w.execute(addr('auxiliary_timer_irq'),limit=100000)
 assert w.ram[0x13]==0
 print('PASS: exact constant-rate pulse budget with delayed position consumption, and shaped completion waits for scheduled end.')
 assert configure_profile(1,3)==1
 set_position(100);put(w.ram,0x64a,100,2)
 assert finite(True,17)==1
 w.ram[0x649]=1
 before=word(0x10,2)
 w.execute(addr('auxiliary_timer_irq'))
 assert w.ram[latch]==1 and w.ram[0x13]==0 and word(0x10,2)==before
 print('PASS: experimental trapezoid/S-profile, exact finite pulses, active configuration refusal and stop-on-native-fault.')
""")
    # Prevent local motion-producing commands from running while the PC
    # inhibit blocks the native drive. Unowned standalone behavior is unchanged.
    replace(root,src+"calibration_work.c","extern volatile uint8_t magnet_lock;\nuint32_t factory_calibrate(uint32_t unused) {\n    if(magnet_lock)return 0;",
        """extern volatile uint8_t magnet_lock,studio_inhibit;
uint32_t factory_calibrate(uint32_t unused) {
    if(magnet_lock||studio_inhibit)return 0;""")
    replace(root,src+"control_flow.c","extern volatile uint8_t magnet_lock;",
        "extern volatile uint8_t magnet_lock,studio_inhibit;")
    replace(root,src+"control_flow.c","uint32_t factory_menu_goto_origin(uint32_t unused) {\n    if(magnet_lock)return 0;",
        """uint32_t factory_menu_goto_origin(uint32_t unused) {
    if(magnet_lock||studio_inhibit)return 0;""")
    replace(root,src+"commands.c","case 0x94: if (LIVE->control_mode&&ORIGIN->mode&&ORIGIN->position!=0xFFFF)",
        "case 0x94: if (!studio_inhibit&&LIVE->control_mode&&ORIGIN->mode&&ORIGIN->position!=0xFFFF)")
    anchor=" print('PASS: experimental trapezoid/S-profile, exact finite pulses, active configuration refusal and stop-on-native-fault.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Real local calibration/origin entry points refuse an inhibited drive.
 assert w.ram[latch]==1
 w.r[0]=0;w.execute(addr('factory_calibrate'));assert w.r[0]==0
 w.r[0]=0;w.execute(addr('factory_menu_goto_origin'));assert w.r[0]==0
 print('PASS: local calibration and return-to-origin blocked while PC output inhibit is active.')
""")
    # Temporary tuning is only part of the primary no-limit candidate.
    # Keep native PID math unchanged; live gain updates occur while inhibited.
    if not include_limits:
        replace(root,src+"sysinfo.c","    if(index==0xfdu)return 0x00010004u;",
            """    if(index==0xfdu)return 0x00010004u;
    if(index==0xfau)return 0x54554e45u;
    if(index==0xf4u){extern volatile uint8_t studio_trial_active;return studio_trial_active;}""")
        replace(root,src+"commands.c","extern volatile uint16_t studio_profile_config;",
            """extern volatile uint16_t studio_profile_config;
extern volatile uint8_t studio_trial_active;
extern uint32_t studio_trial_stage(uint32_t index,uint16_t value);
extern uint32_t studio_trial_restore(void);""")
        replace(root,src+"commands.c","            factory_refresh_mode();\n            result=1;\n        }else if(v<=3",
            """            factory_refresh_mode();
            studio_trial_restore();
            result=1;
        }else if(v<=3""")
        replace(root,src+"commands.c","    case 0xA1: GAINS->kp=be16();",
            """    case 0xA7:case 0xA8:case 0xA9:
        if(studio_owned && studio_inhibit && LIVE->control_mode==2 && !MOTION_MODE &&
           !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)))
            result=studio_trial_stage(op-0xa7u,be16());
        break;
    case 0xA1: if(studio_trial_active)break; GAINS->kp=be16();""")
        for op,field in (("A2","ki"),("A3","kd")):
            replace(root,src+"commands.c","    case 0x"+op+": GAINS->"+field+"=be16();",
                "    case 0x"+op+": if(studio_trial_active)break; GAINS->"+field+"=be16();")
        replace(root,src+"settings.c","__attribute__((noinline)) void copy_runtime_settings(void) {",
            """extern volatile uint8_t studio_trial_active;
extern uint16_t studio_trial_saved[3];
extern uint32_t studio_trial_restore(void);
__attribute__((noinline)) void copy_runtime_settings(void) {""")
        for i,field in enumerate(("kp","ki","kd")):
            replace(root,src+"settings.c","    RECORD->gains."+field+"=GAINS->"+field+";",
                "    RECORD->gains."+field+"=studio_trial_active?studio_trial_saved["+str(i)+"]:GAINS->"+field+";")
        replace(root,src+"settings.c","    factory_pause_control();\n    if (ACTIVE_RECORD==SETTINGS_PAGE)",
            """    factory_pause_control();
    if(studio_trial_restore()){
        RECORD->gains.kp=GAINS->kp;
        RECORD->gains.ki=GAINS->ki;
        RECORD->gains.kd=GAINS->kd;
    }
    if (ACTIVE_RECORD==SETTINGS_PAGE)""")
        replace(root,src+"calibration_work.c","extern volatile uint8_t magnet_lock,studio_inhibit;\nuint32_t factory_calibrate(uint32_t unused) {\n    if(magnet_lock||studio_inhibit)return 0;",
            """extern volatile uint8_t magnet_lock,studio_inhibit,studio_trial_active;
uint32_t factory_calibrate(uint32_t unused) {
    if(magnet_lock||studio_inhibit||studio_trial_active)return 0;""")
        replace(root,src+"control_flow.c","extern volatile uint8_t magnet_lock,studio_inhibit;",
            "extern volatile uint8_t magnet_lock,studio_inhibit,studio_trial_active;")
        replace(root,src+"control_flow.c","uint32_t factory_menu_goto_origin(uint32_t unused) {\n    if(magnet_lock||studio_inhibit)return 0;",
            """uint32_t factory_menu_goto_origin(uint32_t unused) {
    if(magnet_lock||studio_inhibit||studio_trial_active)return 0;""")
        # Save original gains exactly once; revert on PC disable or any native
        # persistent commit. A power cycle also reloads the original record.
        (root/"factory/src/studio_trial.c").write_text("""
#include "factory_layout.h"
volatile uint8_t studio_trial_active;
uint16_t studio_trial_saved[3];
uint32_t studio_trial_stage(uint32_t index,uint16_t value){
    if(index>2)return 0;
    volatile uint16_t *g=PTR(uint16_t,WORK_RAM(WS_PID_GAINS));
    if(!studio_trial_active){
        for(unsigned i=0;i<3;i++)studio_trial_saved[i]=g[i];
        studio_trial_active=1;
    }
    g[index]=value;
    return 1;
}
uint32_t studio_trial_restore(void){
    if(!studio_trial_active)return 0;
    volatile uint16_t *g=PTR(uint16_t,WORK_RAM(WS_PID_GAINS));
    for(unsigned i=0;i<3;i++)g[i]=studio_trial_saved[i];
    studio_trial_active=0;
    return 1;
}
""",encoding="utf-8")
        replace(root,"tools/test_sysinfo.py","  if idx==0xfd:want=0x00010004",
            """  if idx==0xfd:want=0x00010004
  if idx==0xfa:want=0x54554e45
  if idx==0xf4:want=w.ram[syms['studio_trial_active']-BASE]""")
        anchor=" print('PASS: local calibration and return-to-origin blocked while PC output inhibit is active.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 trial=syms['studio_trial_active']-BASE
 def stage(op,value):
  w.ram[0x6a8:0x6bc]=bytes(20)
  frame=bytes((0xe0,op,value>>8,value&255))
  w.ram[0x6ab:0x6b0]=frame+bytes((sum(frame)&255,))
  w.execute(addr('uart_dispatch'))
  return w.ram[0x6b5]
 w.ram[0x735]=2;w.ram[0x5e2]=0;w.ram[0x13]=0
 for i,value in enumerate((1638,1,1638)):put(w.ram,0x5ea+2*i,value,2)
 assert stage(0xa7,1800)==1 and word(0x5ea,2)==1800 and w.ram[trial]==1
 assert stage(0xa8,2)==1 and stage(0xa9,1400)==1
 # Actual native settings snapshot must keep original gains even when
 # unrelated menu changes call copy_runtime_settings during a trial.
 w.execute(addr('copy_runtime_settings'))
 assert [word(0x6f4+42+2*i,2) for i in range(3)]==[1638,1,1638]
 assert [word(0x5ea+2*i,2) for i in range(3)]==[1800,2,1400]
 assert stage(0xa1,123)==0 and word(0x5ea,2)==1800
 w.ram[latch]=0;w.ram[0x5e2]=1
 assert stage(0xa7,123)==0
 assert command(0x8e,0)==1 and w.ram[trial]==0
 assert [word(0x5ea+2*i,2) for i in range(3)]==[1638,1,1638]
 print('PASS: native RAM-only tuning, enabled write refusal, persistent-write refusal and disable rollback.')
""")
    if not include_limits:
        # A native stall has already disabled the power stage in the motion
        # ISR. Latch Studio inhibit and reconcile the state before the native
        # acknowledgement loop. Preserve the factory OLED fault message.
        replace(root,src+"application_ui.c","volatile uint8_t magnet_lock;",
            """volatile uint8_t magnet_lock;
extern volatile uint8_t studio_owned,studio_inhibit;
extern void factory_stop(void);
extern uint32_t studio_trial_restore(void);""")
        replace(root,src+"application_ui.c","    if (!magnet_lock && LIVE->protection==1 && RAM8(STATE+1)) {",
            """    if (!magnet_lock && LIVE->protection==1 && RAM8(STATE+1)) {
        if(studio_owned){
            studio_inhibit=1;
            if(LIVE->control_mode==2)factory_stop();
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
            factory_refresh_mode();
            studio_trial_restore();
        }""")
        # Preserve the original acknowledgement sequence; read_enable_state
        # now remains false even when an external EN pin is still asserted.
        replace(root,"tools/test_sysinfo.py"," vm.callbacks=saved_cb;put(vm.ram,0x62c,BASE+0x358,4);keys[:]=[0,0];put(vm.ram,0x5dd,0,1)",
            """ # Repeat the actual foreground stall/ack path with Studio ownership.
 owner_offset=syms['studio_owned']-BASE;latch_offset=syms['studio_inhibit']-BASE
 trial_offset=syms['studio_trial_active']-BASE;saved_offset=syms['studio_trial_saved']-BASE
 vm.ram[owner_offset]=1;vm.ram[latch_offset]=0;vm.ram[trial_offset]=1
 for i in range(3):
  put(vm.ram,saved_offset+2*i,100+i,2);put(vm.ram,0x5ea+2*i,200+i,2)
 vm.ram[0x735]=2;vm.ram[0x649]=1;vm.ram[0x5e2]=1;vm.ram[0x607]=1;vm.ram[0x13]=2
 events=[]
 def fault_stop(v):
  assert v.ram[latch_offset]==1
  v.ram[0x13]=0;events.append('stop')
 def fault_refresh(v):
  assert v.ram[latch_offset]==1 and v.ram[0x607]==0
  v.ram[0x5e2]=0;events.append('disabled')
 vm.callbacks[addr('factory_stop')]=('stop',fault_stop)
 vm.callbacks[addr('factory_refresh_mode')]=('refresh',fault_refresh)
 keys[:]=[0,1];vm.execute(addr('factory_foreground_ui'))
 assert events==['stop','disabled','disabled'],events
 assert vm.ram[latch_offset]==1 and vm.ram[0x5e2]==0 and vm.ram[0x13]==0 and vm.ram[trial_offset]==0
 assert [int.from_bytes(vm.ram[0x5ea+2*i:0x5ec+2*i],'little') for i in range(3)]==[100,101,102]
 assert ['Wrong',' Protect!','Enter..'] in display
 vm.execute(addr('read_enable_state'));assert vm.r[0]==0
 vm.ram[owner_offset]=vm.ram[latch_offset]=0
 print('PASS: Studio-owned stall acknowledgement retains native warning, cancels motion, restores gains and stays inhibited.')
 vm.callbacks=saved_cb;put(vm.ram,0x62c,BASE+0x358,4);keys[:]=[0,0];put(vm.ram,0x5dd,0,1)""")
        # EN Hold is a persistent physical-EN policy, not the PC inhibit.
        # For Studio-owned sessions, reject a refresh before the foreground
        # can acknowledge a stall, and never report an enabled drive if
        # startup/calibration guards reject the request.
        replace(root,src+"remaining_helpers.c","    if(magnet_lock||studio_inhibit)return 0;",
            """    if(magnet_lock||studio_inhibit)return 0;
    if(studio_owned && (RAM8(WORK_RAM(WS_STALL_FLAG)) ||
       RAM8(WORK_RAM(WS_MOTION_FEEDBACK)) || !LIVE->protection ||
       (LIVE->control_mode && (RAM8(WORK_RAM(WS_ENCODER_STATUS)) ||
       !RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) ||
       RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))!=1 ||
       RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))!=1))))return 0;""")
        replace(root,src+"remaining_helpers.c","    if(magnet_lock||studio_inhibit)return;",
            """    if(magnet_lock||studio_inhibit ||
       (studio_owned && RAM8(WORK_RAM(WS_STALL_FLAG))))return;""")
        replace(root,src+"control_flow.c","void factory_refresh_mode(void) {\n    if (read_enable_state()) {\n        reset_position_state();",
            """extern volatile uint8_t studio_owned,studio_inhibit;
void factory_refresh_mode(void) {
    if(studio_owned && (studio_inhibit || LIVE->control_mode!=2))
        RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
    if (read_enable_state()) {
        reset_position_state();
        /* A serial inhibit or native stall can arrive during reset. */
        if(!studio_owned || read_enable_state()){""")
        replace(root,src+"control_flow.c","        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=1;\n    }\n    else {",
            """        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=1;
        if(!studio_owned || read_enable_state())return;
        }
    }
    {
        if(studio_owned && studio_inhibit){
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
            RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=0;
        }""")
        replace(root,src+"control_flow.c","        fault_indicator_write(0);\n        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;",
            """        if(!studio_owned || !RAM8(WORK_RAM(WS_STALL_FLAG)))fault_indicator_write(0);
        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;""")
        # Restore EN-edge detection before refresh (native pause disables
        # it). For Hold the physical edge is deliberately ignored.
        replace(root,src+"control_flow.c","    if(magnet_lock)return;\n    factory_refresh_mode();",
            """    if(magnet_lock)return;
    if(studio_owned && LIVE->control_mode!=2)step_input_enable();
    factory_refresh_mode();""")
        replace(root,src+"control_flow.c","    }else step_input_enable();",
            "    }else if(!studio_owned)step_input_enable();")
        replace(root,src+"commands.c","    case 0xF3: if (LIVE->control_mode==2&&v<2)",
            "    case 0xF3: if (LIVE->control_mode==2&&v<2 && (!studio_owned||!v))")
        replace(root,src+"commands.c","            studio_owned=studio_inhibit=1;",
            """            studio_owned=studio_inhibit=1;
            RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=0;""")
        # The factory's menu can set UART request even if mode refresh
        # is inhibited. Keep request/drive state consistent in that case.
        replace(root,src+"menu.c","    extern volatile uint8_t magnet_lock;\n    if (!magnet_lock && LIVE->control_mode==2)",
            """    extern volatile uint8_t magnet_lock,studio_inhibit;
    if (!magnet_lock && !studio_inhibit && LIVE->control_mode==2)""")
        anchor=" print('PASS: native RAM-only tuning, enabled write refusal, persistent-write refusal and disable rollback.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Truth table for actual EN policy (low/high/Hold) in OPEN, FOC and UART.
 pin=[0]
 w.callbacks[addr('gpio_read_input_bit')]=('en-pin',lambda v:v.r.__setitem__(0,pin[0]))
 w.ram[magnet]=0;w.ram[0x649]=0;w.ram[0x648]=0;w.ram[0x737]=1
 w.ram[0x620]=0;w.ram[0xb]=1;put(w.ram,0x8dc,1,2);put(w.ram,0x8de,1,2)
 for owned in (0,1):
  w.ram[owner]=owned
  for mode in (0,1,2):
   w.ram[0x735]=mode
   for en in (0,1,2):
    w.ram[0x734]=en
    for request in (0,1):
     w.ram[0x607]=request
     for level in (0,1):
      pin[0]=level
      for inhibited in (0,1):
       w.ram[latch]=inhibited
       w.execute(addr('read_enable_state'))
       expected=0 if inhibited else request if mode==2 else int(en==2 or level==en)
       assert w.r[0]==expected,(owned,mode,en,request,level,inhibited,w.r[0],expected)
 # Fault present before foreground acknowledgement: no gate regardless of Hold.
 w.ram[owner]=1;w.ram[latch]=0;w.ram[0x735]=1;w.ram[0x734]=2;w.ram[0x649]=1
 w.execute(addr('read_enable_state'));assert w.r[0]==0
 for a0 in (0x40000c30,0x40000d30):w.mmio[a0]=0
 w.execute(addr('set_timer_output_field'))
 assert not any(w.mmio[a0]&0x1000 for a0 in (0x40000c30,0x40000d30))
 w.ram[0x649]=0
 for offset in (0x648,0x620):
  w.ram[offset]=1;w.execute(addr('read_enable_state'));assert w.r[0]==0;w.ram[offset]=0
 w.ram[0xb]=0;w.execute(addr('read_enable_state'));assert w.r[0]==0;w.ram[0xb]=1
 w.execute(addr('read_enable_state'));assert w.r[0]==1
 w.execute(addr('set_timer_output_field'))
 assert all(w.mmio[a0]&0x1000 for a0 in (0x40000c30,0x40000d30))
 w.ram[0x735]=2;w.ram[latch]=1;w.ram[0x607]=0
 assert command(0xf3,1)==0 and w.ram[0x607]==0
 print('PASS: native OPEN/FOC/UART EN low/high/Hold truth table, inhibit, fault/calibration guards and legacy-enable refusal during PC ownership.')
 # Exercise real refresh with mocked only peripheral scheduling and encoder
 # reference reset; power gate and neutral compare writes are compiled code.
 vm2=VM(flash,ins,bytearray(8192),{},callbacks={})
 vm2.ram[owner]=1;vm2.ram[0x735]=1;vm2.ram[0x734]=2
 vm2.ram[0x737]=1;vm2.ram[0xb]=1
 put(vm2.ram,0x8dc,1,2);put(vm2.ram,0x8de,1,2)
 for name in ('clock_adc_set_bit19','factory_aux_start','timer2_resume_irq','factory_aux_stop','timer2_pause_irq','clock_adc_stop'):
  vm2.callbacks[addr(name)]=(name,lambda v:None)
 vm2.callbacks[addr('reset_position_state')]=('reset',lambda v:None)
 gates=(0x40000c30,0x40000d30)
 compares=(0x40000c3c,0x40000c40,0x40000d3c,0x40000d40)
 def refresh_real():
  vm2.execute(addr('factory_refresh_mode'),limit=100000)
 def verify_off():
  assert vm2.ram[0x5e2]==0 and vm2.ram[0x607]==0
  assert all(not(vm2.mmio.get(a,0)&0x1000) for a in gates)
  assert all((vm2.mmio.get(a,0)&65535)==1200 for a in compares)
 refresh_real()
 assert vm2.ram[0x5e2]==1 and all(vm2.mmio[a]&0x1000 for a in gates)
 vm2.ram[latch]=1;refresh_real();verify_off()
 vm2.ram[latch]=0;refresh_real()
 assert vm2.ram[0x5e2]==1 and all(vm2.mmio[a]&0x1000 for a in gates)
 vm2.ram[0x649]=1;refresh_real();verify_off()
 vm2.ram[0x649]=0;vm2.ram[0x735]=2;vm2.ram[0x607]=1
 def interrupted_reset(v):
  v.ram[latch]=1
 vm2.callbacks[addr('reset_position_state')]=('reset',interrupted_reset)
 refresh_real();verify_off()
 # Execute the real factory reset, not the mock used for the interruption
 # case. The native controller must hold the newly sampled shaft angle,
 # rather than command a return to its pre-release motor position.
 del vm2.callbacks[addr('reset_position_state')]
 vm2.callbacks[addr('encoder_trimmed_mean')]=('trimmed',lambda v:v.r.__setitem__(0,1234))
 sampled=[12000]
 vm2.callbacks[addr('encoder_lut_read')]=('lut',lambda v:v.r.__setitem__(0,sampled[0]))
 vm2.ram[0x735]=2;vm2.ram[0x734]=2
 put(vm2.ram,0x5e8,25,2);put(vm2.ram,0x654,512,4)
 def read_rebase(o,n=4):return int.from_bytes(vm2.ram[o:o+n],'little')
 for angle in (12000,55000,900):
  sampled[0]=angle
  vm2.ram[latch]=1;refresh_real();verify_off()
  # Model the separate foreground multi-turn coordinate, including a
  # nonzero high word. Enabling must not reset that host-facing reference.
  put(vm2.ram,0x638,(7<<16)|angle,4);put(vm2.ram,0x63c,1,4)
  put(vm2.ram,0x680,0x12345678,4)
  put(vm2.ram,0x690,0x76543210,4)
  vm2.ram[latch]=0;vm2.ram[0x607]=1
  refresh_real()
  assert vm2.ram[0x5e2]==1 and all(vm2.mmio[a]&0x1000 for a in gates)
  assert read_rebase(0x64c,2)==angle and read_rebase(0x64e,2)==angle
  assert read_rebase(0x690)==angle and read_rebase(0x694)==0
  assert read_rebase(0x680)==(angle*25+256)//512
  assert read_rebase(0x638)==((7<<16)|angle) and read_rebase(0x63c)==1
 print('PASS: real factory hold reference resets to newly sampled shaft angle while independent multi-turn coordinate is retained.')
 print('PASS: actual native EN Hold refresh enables, inhibits, re-enables, blocks a pending stall and reconciles interrupted UART enable.')

""")
        # A failed calibration must never replace a usable LUT with
        # duplicate or non-monotonic encoder knots. Validate the complete
        # cyclic sweep before the first calibration flash write.
        replace(root,src+"calibration_work.c","uint32_t calibration_run(uint32_t unused) {",
            """volatile uint8_t studio_cal_fault;
extern void clear_timer_output_field(void);
__attribute__((used,noinline)) uint32_t studio_calibration_valid(void){
    int32_t total=0,previous=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+398);
    if(previous>=16384)return 0;
    for(unsigned i=0;i<200;i++){
        int32_t next=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2*i);
        if(next>=16384)return 0;
        int32_t delta=(int32_t)((uint32_t)(next-previous+8192)&16383u)-8192;
        if(!delta || delta== -8192 ||
           (total && ((delta<0)!=(total<0))))return 0;
        total+=delta;
        previous=next;
    }
    return total==16384 || total== -16384;
}
uint32_t calibration_run(uint32_t unused) {""")
        replace(root,src+"calibration_work.c","    clock_adc_stop();\n    calibration_record_bounds();",
            """    clock_adc_stop();
    clear_timer_output_field();
    reset_compare_values();
    RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;
    if(!studio_calibration_valid()){
        studio_cal_fault=1;
        display_three_lines(TEXT_ADDR("Cal"),TEXT_ADDR("Failed"),TEXT_ADDR("Retry"));
        fault_indicator_write(1);
        factory_delay_ms(1200);
        return 0;
    }
    calibration_record_bounds();""")
        replace(root,src+"calibration_work.c","    uint32_t v=calibration_run(0);",
            "    studio_cal_fault=0;\n    uint32_t v=calibration_run(0);")
        replace(root,src+"remaining_helpers.c","volatile uint8_t studio_inhibit,studio_owned;",
            "volatile uint8_t studio_inhibit,studio_owned;\nextern volatile uint8_t studio_cal_fault;")
        replace(root,src+"remaining_helpers.c","    if(magnet_lock||studio_inhibit ||",
            "    if(magnet_lock||studio_inhibit||studio_cal_fault ||")
        replace(root,src+"remaining_helpers.c","    if(magnet_lock||studio_inhibit)return 0;",
            "    if(magnet_lock||studio_inhibit||studio_cal_fault)return 0;")
        replace(root,src+"commands.c","        extern volatile uint8_t magnet_lock;",
            "        extern volatile uint8_t magnet_lock,studio_cal_fault;")
        replace(root,src+"commands.c","}else if(v==4 && studio_inhibit && !magnet_lock &&",
            "}else if(v==4 && studio_inhibit && !magnet_lock && !studio_cal_fault &&")
        replace(root,src+"sysinfo.c","    if(index==0xfau)return 0x54554e45u;",
            """    if(index==0xfau)return 0x54554e45u;
    if(index==0xf3u){extern volatile uint8_t studio_cal_fault;return studio_cal_fault;}""")
        replace(root,"tools/test_sysinfo.py","  if idx==0xfa:want=0x54554e45",
            """  if idx==0xfa:want=0x54554e45
  if idx==0xf3:want=w.ram[syms['studio_cal_fault']-BASE]""")
        anchor=" print('PASS: actual native EN Hold refresh enables, inhibits, re-enables, blocks a pending stall and reconciles interrupted UART enable.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Knot validation tests use the actual compiled calibration preflight.
 # A full sweep may be increasing or decreasing and cross encoder zero.
 knots=0x100
 # Derive address from the pinned header rather than assuming a new offset.
 import re
 header=(ROOT/'factory/include/workspace_layout.h').read_text()
 knots=int(re.search(r'WS_CALIBRATION_KNOTS\\s*=\\s*(0x[0-9a-fA-F]+)',header).group(1),16)
 for direction in (1,-1):
  for start in (0,37,16000):
   for i in range(200):put(vm2.ram,knots+2*i,(start+direction*(i*16384//200))&16383,2)
   vm2.execute(addr('studio_calibration_valid'));assert vm2.r[0]==1
   put(vm2.ram,knots+2,int.from_bytes(vm2.ram[knots:knots+2],'little'),2)
   vm2.execute(addr('studio_calibration_valid'));assert vm2.r[0]==0
 for i in range(200):put(vm2.ram,knots+2*i,1234,2)
 vm2.execute(addr('studio_calibration_valid'));assert vm2.r[0]==0
 for i in range(200):put(vm2.ram,knots+2*i,(i*16384//200)&16383,2)
 put(vm2.ram,knots+20,16384,2)
 vm2.execute(addr('studio_calibration_valid'));assert vm2.r[0]==0
 vm2.ram[syms['studio_cal_fault']-BASE]=1;vm2.ram[latch]=0;vm2.ram[0x735]=1;vm2.ram[0x734]=2
 refresh_real();verify_off()
 print('PASS: calibration preflight accepts complete cyclic sweeps in both directions, rejects duplicates/out-of-range data, and blocks EN Hold after calibration failure.')
""")
        # If the CPU traps, do not leave the motor PWM gate enabled while
        # looping forever. No recovery or automatic restart is attempted.
        replace(root,src+"reset.c","void default_handler(void) {\n    for (;;) {\n    }\n}\nvoid hardfault_handler(void) {\n    for (;;) {\n    }\n}",
            """extern void clear_timer_output_field(void),reset_compare_values(void);
void hardfault_handler(void) {
    __asm__ volatile("cpsid i":::"memory");
    clear_timer_output_field();
    reset_compare_values();
    for (;;) {}
}
void default_handler(void) {hardfault_handler();}""")
        # Memory and Regs were duplicate "See Studio" placeholders in the
        # ABI 3 overlay. Remove only those redundant custom categories; all
        # native menu entries and 45 diagnostic selectors remain available.
        replace(root,src+"sysinfo.c","#define EXIT_CATEGORY 10u","#define EXIT_CATEGORY 8u")
        replace(root,src+"sysinfo.c","#define EXIT_CATEGORY 9u","#define EXIT_CATEGORY 7u")
        replace(root,src+"sysinfo.c",',"Memory","Regs","Faults"',',"Faults"')
        replace(root,src+"sysinfo.c","static const uint8_t first[]={0,0,0,21,24,33,0,0,39,0};",
            "static const uint8_t first[]={0,0,0,21,24,33,39,0};")
        replace(root,src+"sysinfo.c","""static const uint8_t pages[]={2,1,7,1,3,2,
#ifdef SYSINFO_PROFILE
1,
#else
2,
#endif
1,2,""","static const uint8_t pages[]={2,1,7,1,3,2,2,")
        replace(root,src+"sysinfo.c","""    }else if(category==6||category==7){
        text(rows[0],"See Studio");
        text(rows[1],"Build info");
""","")
        for old,new in (("category==9","category==7"),("category!=9","category!=7")):
            p=root/(src+"sysinfo.c")
            p.write_text(p.read_text().replace(old,new),encoding="utf-8")
        replace(root,"tools/test_sysinfo.py","catpages=[2,1,7,1,3,2,1 if a.profile else 2,1,2]","catpages=[2,1,7,1,3,2,2]")
        replace(root,"tools/test_sysinfo.py",",'Memory','Regs','Faults'",",'Faults'")
        replace(root,"tools/test_sysinfo.py","for _ in range(9):press(0)","for _ in range(7):press(0)")
        # Safe factory-side persistence: close gates before slow flash writes,
        # never trust a partially programmed record, and preserve the last
        # committed record if power was lost during an append.
        replace(root,src+"link_aliases.c","#include <stdint.h>",
            """#include "factory_layout.h"
volatile uint8_t studio_storage_fault;""")
        replace(root,src+"link_aliases.c","    (void)flash_erase_page(addr);",
            """    if(studio_storage_fault)return;
    if(addr<SETTINGS_PAGE || (addr&511u)){studio_storage_fault=1;return;}
    if(flash_erase_page(addr)){studio_storage_fault=1;return;}
    for(unsigned i=0;i<256;i++)
        if(RAM16(addr+2*i)!=65535u){studio_storage_fault=1;return;}""")
        replace(root,src+"link_aliases.c","    (void)flash_program_halfword(addr, v);",
            """    if(!studio_storage_fault &&
       (addr<SETTINGS_PAGE || (addr&1u) ||
        flash_program_halfword(addr,v) || RAM16(addr)!=(uint16_t)v))
        studio_storage_fault=1;""")
        replace(root,src+"link_aliases.c","void factory_pause_control(void) {\n    pause_control_chain();",
            """extern void clear_timer_output_field(void);
void factory_pause_control(void) {
    pause_control_chain();
    clear_timer_output_field();
    reset_compare_values();
    RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;""")
        replace(root,src+"settings.c","        if (RAM16(a)!=0xFFFF) {",
            "        if (RAM16(a+54)==1 && RAM16(a)!=0xffffu) {")
        replace(root,src+"settings.c","    RECORD->valid=1;\n    if (RAM16(ACTIVE_RECORD+54)==1",
            """    extern volatile uint8_t studio_storage_fault;
    extern void fault_indicator_write(uint32_t);
    if(studio_storage_fault)return;
    RECORD->valid=1;
    if (RAM16(ACTIVE_RECORD+54)==1""")
        replace(root,src+"settings.c","    read_active_settings_record();\n    copy_runtime_settings();\n    RAM32",
            """    if(studio_storage_fault){
        fault_indicator_write(1);
        return;
    }
    read_active_settings_record();
    copy_runtime_settings();
    RAM32""")
        replace(root,src+"calibration_work.c","    RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))=1;\n    factory_flash_write(CALIBRATION_LUT_VALID, WORK_RAM(WS_CALIBRATION_LUT_VALID), 1);\n    RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=1;",
            """    extern volatile uint8_t studio_storage_fault;
    if(!studio_storage_fault){
        RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))=1;
        factory_flash_write(CALIBRATION_LUT_VALID, WORK_RAM(WS_CALIBRATION_LUT_VALID), 1);
    }
    if(studio_storage_fault)RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))=0;
    RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=!studio_storage_fault;""")
        replace(root,src+"calibration_work.c","    calibration_record_bounds();\n    if (RAM32",
            """    calibration_record_bounds();
    extern volatile uint8_t studio_storage_fault;
    if(studio_storage_fault){
        display_three_lines(TEXT_ADDR("Cal"),TEXT_ADDR("Failed"),TEXT_ADDR("Retry"));
        fault_indicator_write(1);
        return 0;
    }
    if (RAM32""")
        replace(root,src+"remaining_helpers.c","extern volatile uint8_t studio_cal_fault;",
            "extern volatile uint8_t studio_cal_fault,studio_storage_fault;")
        replace(root,src+"remaining_helpers.c","if(magnet_lock||studio_inhibit||studio_cal_fault ||",
            "if(magnet_lock||studio_inhibit||studio_cal_fault||studio_storage_fault ||")
        # The two guard functions each have the same prefix; the second
        # replacement is anchored by its full return statement.
        replace(root,src+"remaining_helpers.c","    if(magnet_lock||studio_inhibit||studio_cal_fault)return 0;",
            "    if(magnet_lock||studio_inhibit||studio_cal_fault||studio_storage_fault)return 0;")
        replace(root,src+"commands.c","extern volatile uint8_t magnet_lock,studio_cal_fault;",
            "extern volatile uint8_t magnet_lock,studio_cal_fault,studio_storage_fault;")
        replace(root,src+"commands.c","!magnet_lock && !studio_cal_fault &&",
            "!magnet_lock && !studio_cal_fault && !studio_storage_fault &&")
        replace(root,src+"commands.c","            result=LIVE->control_mode==v-1;","            result=!studio_storage_fault && LIVE->control_mode==v-1;")
        replace(root,src+"remaining_helpers.c","extern volatile uint8_t studio_cal_fault,studio_storage_fault;",
            """extern volatile uint8_t studio_cal_fault,studio_storage_fault;
__attribute__((noinline)) uint32_t studio_hard_fault(void){
    return magnet_lock|studio_cal_fault|studio_storage_fault;
}""")
        replace(root,src+"remaining_helpers.c","magnet_lock||studio_inhibit||studio_cal_fault||studio_storage_fault ||",
            "studio_inhibit||studio_hard_fault() ||")
        replace(root,src+"remaining_helpers.c","magnet_lock||studio_inhibit||studio_cal_fault||studio_storage_fault)return 0;",
            "studio_inhibit||studio_hard_fault())return 0;")
        replace(root,src+"commands.c","extern volatile uint8_t magnet_lock,studio_cal_fault,studio_storage_fault;",
            "extern volatile uint8_t magnet_lock,studio_cal_fault,studio_storage_fault;\n        extern uint32_t studio_hard_fault(void);")
        replace(root,src+"commands.c","!magnet_lock && !studio_cal_fault && !studio_storage_fault &&",
            "!studio_hard_fault() &&")
        replace(root,src+"commands.c","    if (n)reply(result, n);",
            """    {extern volatile uint8_t studio_storage_fault;
    if(studio_storage_fault && n==1 && op!=0x3a && op!=0x3e && op!=0x8e)result=0;}
    if (n)reply(result, n);""")
        replace(root,src+"sysinfo.c","    if(index==0xf3u){extern volatile uint8_t studio_cal_fault;return studio_cal_fault;}",
            """    if(index==0xf3u){extern volatile uint8_t studio_cal_fault;return studio_cal_fault;}
    if(index==0xf2u){extern volatile uint8_t studio_storage_fault;return studio_storage_fault;}""")
        replace(root,"tools/test_sysinfo.py","  if idx==0xf3:want=w.ram[syms['studio_cal_fault']-BASE]",
            """  if idx==0xf3:want=w.ram[syms['studio_cal_fault']-BASE]
  if idx==0xf2:want=w.ram[syms['studio_storage_fault']-BASE]""")
        anchor=" print('PASS: calibration preflight accepts complete cyclic sweeps in both directions, rejects duplicates/out-of-range data, and blocks EN Hold after calibration failure.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Settings journal: ignore a later incomplete record rather than
 # discarding a valid earlier record. No simulated flash is programmed.
 ff=bytearray(flash)
 for i in range(0x7c00,0x7e00):ff[i]=255
 put(ff,0x7c00,16,2);put(ff,0x7c36,1,2)
 put(ff,0x7c40,32,2);put(ff,0x7c76,1,2)
 put(ff,0x7c80,64,2) # interrupted append, validity still erased
 journal=VM(bytes(ff),ins,bytearray(8192),{})
 journal.execute(addr('select_settings_record'))
 assert int.from_bytes(journal.ram[4:8],'little')==0x7c40
 vm2.ram[syms['studio_cal_fault']-BASE]=0
 vm2.ram[syms['studio_storage_fault']-BASE]=1
 refresh_real();verify_off()
 print('PASS: settings journal selects last complete record; storage fault blocks Hold.')
 sf=syms['studio_storage_fault']-BASE
 calls=[]
 def programmed(v):
  calls.append((v.r[0],v.r[1]));v.r[0]=0
 journal.callbacks[addr('flash_program_halfword')]=('program',programmed)
 journal.r[:2]=[0x7c00,16];journal.execute(addr('factory_flash_halfword'))
 assert journal.ram[sf]==0 and calls==[(0x7c00,16)]
 journal.r[:2]=[0x7c00,17];journal.execute(addr('factory_flash_halfword'))
 assert journal.ram[sf]==1
 journal.r[:2]=[0x7c02,3];journal.execute(addr('factory_flash_halfword'))
 assert len(calls)==2
 journal.ram[sf]=0;journal.r[:2]=[0x7bfc,1];journal.execute(addr('factory_flash_halfword'))
 assert journal.ram[sf]==1 and len(calls)==2
 def erased(v):
  calls.append(('erase',v.r[0]));v.r[0]=0
 journal.callbacks[addr('flash_erase_page')]=('erase',erased)
 journal.ram[sf]=0;journal.r[0]=0x8000;journal.execute(addr('factory_flash_erase'))
 assert journal.ram[sf]==0
 journal.r[0]=0x7c00;journal.execute(addr('factory_flash_erase'))
 assert journal.ram[sf]==1
 journal.ram[sf]=0;journal.r[0]=0x7a00;journal.execute(addr('factory_flash_erase'))
 assert journal.ram[sf]==1 and calls[-1]==('erase',0x7c00)
 print('PASS: compiled flash readback, sticky failure, partial erase and reserved-region refusal.')
 # Exercise the real flash register/key/program paths under the upstream
 # idealized NOR model, with injected busy timeout and stuck mode.
 from persistence import FlashVM
 for failure in ('none','busy','mode','mismatch'):
  sim=FlashVM(bytes(ff),ins,bytearray(8192),{})
  sim.busy=failure=='busy';sim.refuse_mode=failure=='mode'
  sim.r[0]=0x7c00;sim.execute(addr('factory_flash_erase'))
  if failure in ('busy','mode'):
   assert sim.ram[sf]==1 and not sim.operations
   continue
  assert sim.ram[sf]==0 and sim.operations==[('erase',0x7c00)]
  sim.r[:2]=[0x7c00,0x1234];sim.execute(addr('factory_flash_halfword'))
  assert sim.ram[sf]==0 and sim.read(0x7c00,2)==0x1234
  if failure=='mismatch':
   sim.r[:2]=[0x7c00,0xffff];sim.execute(addr('factory_flash_halfword'))
   assert sim.ram[sf]==1 # NOR cannot change zero bits back to one
  assert bytes(sim.flash[:0x7c00])==bytes(ff[:0x7c00])
 print('PASS: actual compiled flash primitives under NOR model, busy and mode failures, readback mismatch, preserved reserved prefix.')

 parser=VM(flash,ins,bytearray(8192),{})
 def parse(address,op,args,bad=False):
  parser.ram[0x6a8:0x6bc]=bytes(20)
  body=bytes((address,op,*args))
  frame=body+bytes(((sum(body)+int(bad))&255,))
  for b in frame:
   parser.r[:3]=[BASE+0x6a8,address,b];parser.execute(addr('uart_receive_byte'))
  assert parser.ram[0x6a9]==int(not bad),(frame.hex(),bad)
 for address in range(0xe0,0xea):
  for selector in (*range(45),0xf2,0xf3,0xf4,0xf9,0xfa,0xfb,0xfc,0xfd,0xfe):
   parse(address,0x8d,[selector]);parse(address,0x8d,[selector],True)
  for action in range(5):parse(address,0x8e,[action]);parse(address,0x8e,[action],True)
  for op in (0x30,0x3a,0x3d,0xf7):parse(address,op,[])
 for address in (0xe0,0xe9):
  for value in range(256):
   for op in (0xa1,0xa6,0xa7,0xa8,0xa9):
    parse(address,op,[value,address]);parse(address,op,[address,value])
   for position in range(5):
    args=[0x81,0,0,0,1];args[position]=value
    parse(address,0xfd,args)
 print('PASS: compiled UART address/argument/checksum collision coverage for Studio commands.')

""")
        # Every SPI read uses the same transaction; do not duplicate the
        # entire polling sequence in the status and angle callers.
        replace(root,src+"encoder_io.c","static inline __attribute__((always_inline)) int read_pair(",
            "static __attribute__((noinline)) int read_pair(")
        # A slot is blank only if all 64 bytes are erased.
        replace(root,src+"settings.c","for (unsigned i=0;i<22;i++)if",
            "for (unsigned i=0;i<32;i++)if")
        # Timeout is not angle zero. Always release CS and inhibit closed-loop
        # output before returning to a caller that expects a numerical angle.
        p=root/(src+"encoder_io.c")
        body=p.read_text()
        body=body.replace("if (!spi_wait(4))return 0;","if (!spi_wait(4))goto failed;")
        body=body.replace("if (!spi_wait(2))return 0;","if (!spi_wait(2))goto failed;")
        p.write_text(body,encoding="utf-8")
        replace(root,src+"encoder_io.c","    SPI_SELECT=1;\n    return 1;\n}",
            """    SPI_SELECT=1;
    return 1;
failed:
    SPI_SELECT=1;
    return 0;
}""")
        replace(root,src+"encoder_io.c","uint32_t factory_read_encoder(void) {\n    uint32_t hi, lo;\n    if (!read_pair(&hi, &lo))return 0;",
            """extern void factory_pause_control(void),fault_indicator_write(uint32_t);
uint32_t factory_read_encoder(void) {
    uint32_t hi, lo;
    if (!read_pair(&hi, &lo)){
        if(LIVE->control_mode){
            RAM8(WORK_RAM(WS_ENCODER_STATUS))=4;
            factory_pause_control();
            fault_indicator_write(1);
        }
        return 0;
    }""")
        replace(root,src+"remaining_helpers.c","return magnet_lock|studio_cal_fault|studio_storage_fault;",
            "return magnet_lock|studio_cal_fault|studio_storage_fault|(LIVE->control_mode && RAM8(WORK_RAM(WS_ENCODER_STATUS))==4);")
        replace(root,src+"control_flow.c","if(!studio_owned || read_enable_state()){","if(read_enable_state()){")
        replace(root,src+"control_flow.c","if(!studio_owned || read_enable_state())return;","if(read_enable_state())return;")
        replace(root,src+"control_flow.c","extern volatile uint8_t studio_owned,studio_inhibit;\nvoid factory_refresh_mode",
            "extern volatile uint8_t studio_owned,studio_inhibit;\nextern uint32_t studio_hard_fault(void);\nvoid factory_refresh_mode")
        replace(root,src+"control_flow.c","if(!studio_owned || !RAM8(WORK_RAM(WS_STALL_FLAG)))fault_indicator_write(0);",
            "if(!studio_hard_fault() && (!studio_owned || !RAM8(WORK_RAM(WS_STALL_FLAG))))fault_indicator_write(0);")
        replace(root,src+"calibration_work.c","if(!studio_calibration_valid()){",
            "if(RAM8(WORK_RAM(WS_ENCODER_STATUS))==4 || !studio_calibration_valid()){")
        anchor=" print('PASS: compiled UART address/argument/checksum collision coverage for Studio commands.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # A genuine SPI timeout must deassert CS even on an OPEN motor.
 # Closed-loop fault shuts the gates and cannot be mistaken for a
 # successfully enabled drive after refresh. Peripheral status is modeled.
 class FaultVM(VM):
  def step(self,p):
   # The upstream interpreter is sequential; model the architectural
   # barriers and interrupt mask as explicit instruction checkpoints.
   if p in self.ins:
    size,op,arg=self.ins[p]
    if op in ('dsb','isb','dmb','cpsid'):
     self.barriers.append(op);return p+size
   return super().step(p)
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs);self.barriers=[]
 spi=FaultVM(flash,ins,bytearray(8192),{0x40000808:0})
 spi.ram[0x735]=0
 spi.execute(addr('factory_read_encoder'))
 assert spi.mmio[0x40000804]==1 and spi.ram[0x620]==0
 spi.ram[0x735]=1;spi.ram[0x734]=2;spi.ram[0x5e2]=1
 for a0 in gates:spi.mmio[a0]=0x1000
 spi.execute(addr('factory_read_encoder'))
 assert spi.mmio[0x40000804]==1 and spi.ram[0x620]==4
 assert spi.ram[0x5e2]==0 and all(not(spi.mmio[a0]&0x1000) for a0 in gates)
 assert all((spi.mmio[a0]&65535)==1200 for a0 in compares)
 spi.execute(addr('read_enable_state'));assert spi.r[0]==0
 print('PASS: actual SPI timeout deasserts CS and disables closed-loop gates, preserving OPEN operation.')
 # The chip's two returned bytes encode a 14-bit angle. Check all
 # byte boundary patterns, including a legitimate zero angle.
 class EncoderVM(VM):
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs);self.rx=[];self.tx=[]
  def read(self,a,n):
   if a==0x40000808:return 6
   if a==0x4000080c:return self.rx.pop(0)
   return super().read(a,n)
  def write(self,a,n,v):
   if a==0x4000080c:self.tx.append(v)
   return super().write(a,n,v)
 for angle in (0,1,63,64,8191,8192,16382,16383):
  good=EncoderVM(flash,ins,bytearray(8192),{})
  good.ram[0x735]=1
  good.rx=[0,angle>>6,0,(angle&63)<<2]
  good.execute(addr('factory_read_encoder'))
  assert good.r[0]==angle and good.ram[0x620]==0 and not good.rx
  assert good.tx==[0x83,0x55,0x84,0xa0] and good.mmio[0x40000804]==1
 print('PASS: compiled encoder SPI success path preserves transaction order and 14-bit angle, including zero.')
 # CPU exception vectors must shut down actual gates before halting.
 for entry in ('hardfault_handler','default_handler'):
  trap=FaultVM(flash,ins,bytearray(8192),{a0:0x1000 for a0 in gates})
  for a0 in compares:trap.mmio[a0]=100
  try:trap.execute(addr(entry),limit=1000)
  except AssertionError as exc:assert exc.args[0][0]=='instruction limit',exc
  else:raise AssertionError('exception handler returned')
  assert 'cpsid' in trap.barriers
  assert all(not(trap.mmio[a0]&0x1000) for a0 in gates)
  assert all((trap.mmio[a0]&65535)==1200 for a0 in compares)
 print('PASS: compiled CPU exception vectors mask interrupts, clear gates and neutralize compares before halting.')


""")
        # Consolidate the slow calibration step sequence, which otherwise
        # expands the same phase update and 50 ms delay eight times.
        replace(root,src+"calibration_work.c","static inline __attribute__((always_inline)) void sweep_step(",
            "static __attribute__((noinline)) void sweep_step(")
        # Both sweep directions use identical stepping and timing.
        replace(root,src+"calibration_work.c","""void calibration_step_forward(void) {
    sweep_step(128);
    sweep_step(128);
    if (RAM16(WORK_RAM(0x05e8u))==50) {
        sweep_step(128);
        sweep_step(128);
    }
}
void calibration_step_reverse(void) {
    sweep_step(0u-128);
    sweep_step(0u-128);
    if (RAM16(WORK_RAM(0x05e8u))==50) {
        sweep_step(0u-128);
        sweep_step(0u-128);
    }
}""",
            """static __attribute__((noinline)) void sweep_pair(uint32_t delta){
    sweep_step(delta);
    sweep_step(delta);
    if(RAM16(WORK_RAM(0x05e8u))==50){
        sweep_step(delta);
        sweep_step(delta);
    }
}
void calibration_step_forward(void){sweep_pair(128);}
void calibration_step_reverse(void){sweep_pair(0u-128);}""")
        # Serialize local mutating callbacks against UART writes. Read-only
        # diagnostics and disable remain available during local operations.
        replace(root,src+"menu_navigation.c","#include \"sysinfo.h\"",
            """#include "sysinfo.h"
volatile uint8_t studio_local_busy;""")
        replace(root,src+"menu_navigation.c","        if (RAM32(MENU_BASE+8)) {\n            ((Callback)",
            """        studio_local_busy=1;
        if (RAM32(MENU_BASE+8)) {
            ((Callback)""")
        replace(root,src+"menu_navigation.c","            else ((Callback)(uintptr_t)RAM32(row+12))(255);\n        }\n    }",
            """            else ((Callback)(uintptr_t)RAM32(row+12))(255);
        }
        studio_local_busy=0;
    }""")
        replace(root,src+"commands.c","    switch (op) {\n    case 0x30:",
            """    extern volatile uint8_t studio_local_busy;
    if(studio_local_busy && !(op==0x8d || (op>=0x30 && op<=0x3a) ||
       op==0x3e || (op==0x8e && !v))){
        reply(0,1);
        return;
    }
    switch (op) {
    case 0x30:""")
        # Calibration's temporary configuration must not be visible to the
        # resumed control loops. A concurrent disable must prevent saving
        # a sweep that was interrupted before it reached the end.
        replace(root,src+"calibration_work.c","if(RAM8(WORK_RAM(WS_ENCODER_STATUS))==4 || !studio_calibration_valid()){",
            "if(studio_inhibit || RAM8(WORK_RAM(WS_ENCODER_STATUS))==4 || !studio_calibration_valid()){")
        replace(root,src+"calibration_work.c","volatile uint8_t studio_cal_fault;",
            "volatile uint8_t studio_cal_fault;\nextern volatile uint8_t studio_inhibit,studio_storage_fault;\nextern uint32_t encoder_startup_status(void);")
        replace(root,src+"calibration_work.c","    if (RAM32(0x4000580cu)&1u)factory_resume_control();\n    else reset_compare_values();",
            "    reset_compare_values();")
        replace(root,src+"calibration_work.c","    if(magnet_lock||studio_inhibit||studio_trial_active)return 0;",
            "    if(magnet_lock||studio_inhibit||studio_trial_active||studio_storage_fault)return 0;")
        replace(root,src+"calibration_work.c","    uint16_t m=RAM16(WORK_RAM(WS_RUNTIME_SETTINGS)), c=RAM16(WORK_RAM(WS_EXTRA_SETTINGS));",
            """    if(RAM8(WORK_RAM(WS_ENCODER_STATUS))==4 && encoder_startup_status())return 0;
    uint16_t m=RAM16(WORK_RAM(WS_RUNTIME_SETTINGS)), c=RAM16(WORK_RAM(WS_EXTRA_SETTINGS));""")
        replace(root,src+"calibration_work.c","    RAM16(WORK_RAM(WS_EXTRA_SETTINGS))=c;\n    return v;",
            """    RAM16(WORK_RAM(WS_EXTRA_SETTINGS))=c;
    if(v && (RAM32(0x4000580cu)&1u))factory_resume_control();
    return v;""")
        anchor=" print('PASS: compiled CPU exception vectors mask interrupts, clear gates and neutralize compares before halting.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Busy local operation cannot be interrupted by a second persistent
 # transaction or enable; the emergency inhibit is still accepted.
 w.ram[syms['studio_local_busy']-BASE]=1
 w.ram[latch]=0
 for op,arg in ((0x83,1),(0x82,2),(0x80,0),(0x8e,4),(0xa1,0),(0xfd,1),(0x3f,0)):
  assert command(op,arg)==0,(op,arg)
 assert command(0x8e,0)==1 and w.ram[latch]==1
 w.ram[syms['studio_local_busy']-BASE]=0
 print('PASS: local operation interlock rejects conflicting UART commands but preserves Disable.')
""")
        # Open firmware must not depend on a factory enrollment word or
        # the reconstructed hardware identity transform. Leave the original
        # identity page untouched; normal electrical/encoder diagnostics
        # and all existing output guards still run.
        replace(root,src+"application_flow.c","    uint32_t ok=factory_identity_check();\n    factory_config_pins();\n    if (!ok)for (;;)fault_indicator_toggle(255, 1000);",
            "    factory_config_pins();")
        # Keep only the physical initialization checkpoints callable in
        # the linked candidate, so the actual reset path can be executed.
        import re
        boot_names={"factory_system_init","factory_board_init","factory_config_pins","factory_startup_diagnostics"}
        found=set()
        for boot_file in (root/"factory/src").glob("*.c"):
            boot_body=boot_file.read_text(encoding="utf-8")
            for name in boot_names:
                pattern=r"(?m)^void "+name+r"\(void\)\s*\{"
                def preserve_boot(m):
                    found.add(name)
                    return "__attribute__((used,noinline)) "+m[0]
                boot_body=re.sub(pattern,preserve_boot,boot_body)
            boot_file.write_text(boot_body,encoding="utf-8")
        if found!=boot_names:raise RuntimeError("Missing boot checkpoint "+str(boot_names-found))
        anchor=" print('PASS: local operation interlock rejects conflicting UART commands but preserves Disable.')"
        replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Run the actual reset vector through the relocated initialization to the
 # normal diagnostic entry. Neither identity nor enrollment is accessed.
 # Vary reserved data and poison RAM to catch accidental boot dependencies.
 from integration import Checkpoint
 import random
 rng=random.Random(42)
 assert 'factory_identity_check' not in syms,'factory identity gate still linked'
 for pattern in (0,255,165):
  bootflash=bytearray(flash)
  bootflash[0x7a00:0x7c00]=bytes([pattern])*512
  class BootVM(FaultVM):
   def read(self,a,n):
    assert not (0x7a00<=a<0x10000),'boot unexpectedly reads reserved identity/settings before diagnostics'
    return super().read(a,n)
   def write(self,a,n,v):
    assert not (0<=a<0x10000),'boot unexpectedly programs flash before diagnostics'
    return super().write(a,n,v)
  def reached(v):
   assert v.ram[12]==1
   raise Checkpoint
  names=('factory_system_init','factory_board_init','factory_config_pins')
  mocks={addr(name):(name,lambda v:None) for name in names}
  mocks[addr('factory_startup_diagnostics')]=('diagnostics',reached)
  boot=BootVM(bytes(bootflash),ins,bytearray(rng.getrandbits(8) for _ in range(8192)),{},callbacks=mocks)
  try:boot.execute(int.from_bytes(bootflash[4:8],'little')&~1,limit=100000)
  except Checkpoint:pass
  else:raise AssertionError('startup diagnostics not reached')
  assert boot.calls==['factory_system_init','factory_system_init','factory_board_init','factory_config_pins','diagnostics'],boot.calls
 print('PASS: compiled reset reaches normal startup diagnostics with blank, zeroed or arbitrary identity; no identity reads/writes or enrollment.')
""")
        return
    # Calibrated travel-limit research, same volatile ownership as trajectories.
    replace(root,src+"sysinfo.c","    if(index==0xfdu)return 0x00010004u;",
        """    if(index==0xfdu)return 0x00010005u;
    if(index>=0xf5u && index<=0xf8u){
        extern uint32_t studio_limit_read(uint32_t);
        return studio_limit_read(index);
    }""")
    replace(root,src+"sysinfo.c",'text(rows[2],"Core ABI4");','text(rows[2],"Core ABI5");')
    replace(root,src+"commands.c","extern uint32_t studio_prepare_move(uint32_t count, uint8_t rate);",
        """extern uint32_t studio_prepare_move(uint32_t count, uint8_t rate);
extern uint32_t studio_limit_command(uint32_t action);
extern uint32_t studio_limit_allows_enable(void);""")
    replace(root,src+"commands.c","        }else if(v==4 && studio_inhibit && !magnet_lock && !MOTION_MODE &&",
        """        }else if(v>=5 && v<=8 && studio_owned && studio_inhibit &&
                 !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) && !MOTION_MODE){
            result=studio_limit_command(v);
        }else if(v==4 && studio_limit_allows_enable() && studio_inhibit && !magnet_lock && !MOTION_MODE &&""")
    replace(root,src+"control_flow.c","void factory_refresh_mode(void) {",
        """extern uint32_t studio_limit_rebase(void);
void factory_refresh_mode(void) {""")
    replace(root,src+"control_flow.c","        set_timer_output_field();",
        """        if(studio_limit_rebase()){
        set_timer_output_field();""")
    replace(root,src+"control_flow.c","        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=1;\n    }\n    else {",
        """        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=1;
        return;
        }
    }
    {""")
    replace(root,src+"motion_controller.c","static inline uint32_t round_q9(uint32_t raw) {",
        """extern uint32_t studio_limit_check(uint32_t measured,uint32_t commanded);
static inline uint32_t round_q9(uint32_t raw) {""")
    replace(root,src+"motion_controller.c","        if ((int32_t)abs_word((uint32_t)(POSITION->encoder-POSITION->previous_encoder))<30",
        """        if(!studio_limit_check((uint32_t)POSITION->encoder,(uint32_t)POSITION->interpolated_target)){
            /* Use the original native stall shutdown sequence. Keep ADC DMA
             * masked, stop command progression and latch the PC inhibit. */
            pause_control_chain();
            clear_timer_output_field();
            reset_compare_values();
            fault_indicator_write(1);
            RAM32(0x40005814u)=0xfeu;
            return;
        }
        if ((int32_t)abs_word((uint32_t)(POSITION->encoder-POSITION->previous_encoder))<30""")
    replace(root,src+"encoder.c","extern uint32_t factory_read_encoder(void);",
        """extern uint32_t factory_read_encoder(void);
extern volatile uint32_t studio_limit_observations;""")
    replace(root,src+"encoder.c","    RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_HIGH))=high;\n}",
        """    RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_HIGH))=high;
    ++studio_limit_observations;
}""")
    replace(root,src+"calibration_work.c","uint32_t factory_calibrate(uint32_t unused) {",
        """extern uint32_t studio_limit_calibration_allowed(void);
uint32_t factory_calibrate(uint32_t unused) {
    if(!studio_limit_calibration_allowed())return 0;""")
    (root/"factory/include/factory_limits.h").write_bytes((source/"factory_limits.h").read_bytes())
    module=(source/"factory_limits.c").read_text(encoding="utf-8")
    (root/"factory/src/factory_limits.c").write_text(module+"""
#include "factory_layout.h"
extern volatile uint8_t studio_inhibit;
FactoryLimits studio_limits;
volatile uint32_t studio_limit_observations;
static uint32_t last_capture_observation;
static uint32_t calibrated(void){
    return LIVE->control_mode && !RAM8(WORK_RAM(WS_ENCODER_STATUS)) &&
        RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) &&
        RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))==1 &&
        RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))==1;
}
static void latch_limit(void){
    studio_limits.flags|=FACTORY_LIMIT_FAULT;
    studio_inhibit=1;
    RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
    RAM8(WORK_RAM(WS_UART_MOTION_STATE))=0;
    RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;
}
uint32_t studio_limit_read(uint32_t index){
    if(index==0xf8u)return studio_limits.flags;
    if(index==0xf7u)return studio_limits.lower;
    if(index==0xf6u)return studio_limits.upper;
    return studio_limit_observations;
}
uint32_t studio_limit_command(uint32_t action){
    if(action!=8u){
        if(!calibrated() || !studio_limit_observations ||
           studio_limit_observations==last_capture_observation)return 0;
        last_capture_observation=studio_limit_observations;
    }
    return factory_limits_capture(&studio_limits,(uint8_t)action,
                                  RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_LOW)));
}
uint32_t studio_limit_allows_enable(void){
    if(studio_limits.flags&FACTORY_LIMIT_FAULT)return 0;
    if(!(studio_limits.flags&FACTORY_LIMIT_ARMED))return 1;
    return calibrated() && inside(&studio_limits,RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_LOW)));
}
uint32_t studio_limit_rebase(void){
    if(!(studio_limits.flags&FACTORY_LIMIT_ARMED))return !(studio_limits.flags&FACTORY_LIMIT_FAULT);
    if(calibrated() && factory_limits_rebase(&studio_limits,RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_LOW)),
                (uint16_t)RAM32(WORK_RAM(WS_FEEDBACK_POSITION_LOW))))return 1;
    latch_limit();return 0;
}
uint32_t studio_limit_check(uint32_t measured,uint32_t commanded){
    if(factory_limits_check(&studio_limits,measured,commanded))return 1;
    latch_limit();return 0;
}
uint32_t studio_limit_calibration_allowed(void){return !studio_limits.flags;}
""",encoding="utf-8")
    replace(root,"tools/test_sysinfo.py","  if idx==0xfd:want=0x00010004",
        """  if idx==0xfd:want=0x00010005
  if idx==0xf8:want=w.ram[syms['studio_limits']-BASE+12]
  if idx in (0xf7,0xf6):
   o=syms['studio_limits']-BASE+(0 if idx==0xf7 else 4)
   want=int.from_bytes(w.ram[o:o+4],'little')
  if idx==0xf5:
   o=syms['studio_limit_observations']-BASE
   want=int.from_bytes(w.ram[o:o+4],'little')""")
    anchor=" print('PASS: experimental trapezoid/S-profile, exact finite pulses, active configuration refusal and stop-on-native-fault.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Native disabled capture, wrap-safe rebase and fault latch.
 w.ram[owner]=w.ram[latch]=1;w.ram[0x5e2]=0;w.ram[0x13]=0;w.ram[0x649]=0
 obs=syms['studio_limit_observations']-BASE
 def observation(position):
  put(w.ram,obs,word(obs)+1,4);put(w.ram,0x638,position&0xffffffff,4)
 observation(0xffff0000)
 assert command(0x8e,5)==1
 assert command(0x8e,6)==0 # require a new encoder observation
 observation(0x10000);assert command(0x8e,6)==1
 observation(0xfffffff0);assert command(0x8e,7)==1
 put(w.ram,0x690,16,4)
 w.execute(addr('studio_limit_rebase'));assert w.r[0]==1
 w.r[:2]=[16,0x10000];w.execute(addr('studio_limit_check'));assert w.r[0]==1
 w.r[:2]=[16,0x10001];w.execute(addr('studio_limit_check'));assert w.r[0]==0
 assert w.ram[latch]==1 and w.ram[0x5e2]==0
 assert command(0x8e,4)==0 and command(0x8e,8)==1
 # Exercise the real motion IRQ trip path and output gate/PWM reset registers,
 # not merely the helper that compares positions.
 observation(100);assert command(0x8e,5)==1
 observation(200);assert command(0x8e,6)==1
 observation(150);assert command(0x8e,7)==1
 put(w.ram,0x690,150,4)
 w.execute(addr('studio_limit_rebase'));assert w.r[0]==1
 w.ram[latch]=0;w.ram[0x5e2]=1;w.ram[0x607]=1
 w.ram[0x738]=0 # interpolation disabled
 put(w.ram,0x5e8,25,2)
 w.callbacks[addr('factory_read_encoder')]=('encoder',lambda v:v.r.__setitem__(0,150))
 w.callbacks[addr('encoder_lut_read')]=('lut',lambda v:v.r.__setitem__(0,150))
 def ret64(v,n):v.r[:2]=[n,0]
 w.callbacks[addr('factory_multiply64')]=('product',lambda v:ret64(v,0))
 w.callbacks[addr('factory_scaled_position')]=('target',lambda v:ret64(v,201))
 pauses=[]
 w.callbacks[addr('pause_control_chain')]=('pause',lambda v:pauses.append(1))
 w.mmio[0x40021014]=0x80000
 for a0 in (0x40000c30,0x40000d30):w.mmio[a0]=0x1000
 for a0 in (0x40000c3c,0x40000c40,0x40000d3c,0x40000d40):w.mmio[a0]=0
 w.execute(addr('motion_timer_irq'),limit=100000)
 assert pauses==[1] and w.ram[latch]==1 and w.ram[0x5e2]==0 and w.ram[0x607]==0
 assert not (w.mmio[0x40021014]&0x80000)
 for a0 in (0x40000c30,0x40000d30):assert not(w.mmio[a0]&0x1000)
 for a0 in (0x40000c3c,0x40000c40,0x40000d3c,0x40000d40):assert w.mmio[a0]&65535==1200
 assert w.mmio[0x40005814]==0xfe
 assert command(0x8e,4)==0
 print('PASS: experimental calibrated travel capture, rebase, target breach, actual IRQ output gating and latched inhibit.')
""")

if __name__=="__main__":apply_experimental(Path(sys.argv[1]), "--without-limits" not in sys.argv[2:])
