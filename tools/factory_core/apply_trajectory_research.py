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
extern FactoryProfile studio_profile;""")
    replace(root,src+"auxiliary_timer.c","            if (mode==1) {",
        """            if(studio_owned && mode &&
                (studio_inhibit || !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) ||
                 RAM8(WORK_RAM(WS_STALL_FLAG)))){
                /* Do not advance the command after a native fault/disable. */
                studio_inhibit=1;
                RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
                RAM8(state)=0;
                studio_profile.denominator=0;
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
    (root/"factory/src/factory_profile.c").write_text(module+"""
volatile uint16_t studio_profile_config;
FactoryProfile studio_profile;
uint32_t studio_prepare_move(uint32_t count,uint8_t rate){
    studio_profile.denominator=0;
    if(!count || count>102400u || !rate || rate>127u)return 0;
    uint16_t config=studio_profile_config;
    if(!(config>>8))return 1;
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
    if not include_limits:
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
