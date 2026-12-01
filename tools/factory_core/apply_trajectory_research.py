"""Experimental ABI 4 overlay. Not used by the production factory publisher."""
from pathlib import Path
import sys
from apply_studio_interface import apply

def replace(root,relative,old,new):
    p=root/relative
    body=p.read_text(encoding="utf-8")
    if body.count(old)!=1:raise RuntimeError("Unexpected factory source: "+relative+" / "+old[:80])
    p.write_text(body.replace(old,new,1),encoding="utf-8")

def apply_experimental(root):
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
if __name__=="__main__":apply_experimental(Path(sys.argv[1]))
