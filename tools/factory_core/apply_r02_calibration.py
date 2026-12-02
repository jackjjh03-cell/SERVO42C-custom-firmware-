#!/usr/bin/env python3
"""Add an explicit PC request to the original R02 calibration entry.

Keep the proven sweep, phase order, current command, encoder/LUT and flash
routines. No new initialization, timers, ADC algorithm or calibration math.
The normal hardware inhibit stays asserted throughout a remote calibration;
only the native sweep may deliberately open the gates. A cancellation closes
gates immediately; before flash commit it rejects the sweep. During flash
commit the write cannot be rolled back, so the operator must inspect the LUT.
"""
import pathlib
import sys
from apply_trajectory_research import replace

def apply(root):
    src="factory/src/"
    # All core files except the explicit command/foreground/calibration UI
    # boundaries must remain byte-identical to the pinned patched source.
    allowed={"commands.c","application_flow.c","calibration_work.c","menu_navigation.c","sysinfo.c"}
    protected={p:p.read_bytes() for p in (root/src).glob("*.c") if p.name not in allowed}
    replace(root,src+"commands.c",'#include "sysinfo.h"','#include "sysinfo.h"\nextern volatile uint8_t studio_cal_state;')
    # 0=idle,1=queued,2=sweeping,3=cancel,4=success,5=failed/cancelled.
    replace(root,src+"commands.c","            studio_owned=studio_inhibit=1;",
        """            studio_owned=studio_inhibit=1;
            if(studio_cal_state==1 || studio_cal_state==2)studio_cal_state=3;""")
    # Queue only from an explicitly inhibited, idle, owned session.
    replace(root,src+"commands.c","        }else if(v<=3 && studio_inhibit",
        """        }else if(v==5 && studio_owned && studio_inhibit && LIVE->control_mode &&
                 !magnet_lock && !studio_storage_fault && !studio_trial_active &&
                 !MOTION_MODE && !CONTROL_ACTIVE && !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
                 LIVE->motion_saved_raw==65535u && !RAM8(WORK_RAM(WS_ORIGIN_RETURN_PENDING)) &&
                 !RAM8(WORK_RAM(WS_ORIGIN_SET_PENDING))){
            studio_local_busy=1;studio_cal_state=1;result=1;
        }else if(v<=3 && studio_inhibit""")
    replace(root,src+"application_flow.c","void application_main(void) {",
        """extern volatile uint8_t studio_cal_state;
extern void studio_cal_poll(void);
void application_main(void) {""")
    replace(root,src+"application_flow.c","        factory_foreground_ui();\n        update_multiturn_angle();",
        """        if(studio_cal_state && studio_cal_state<4)studio_cal_poll();
        factory_foreground_ui();
        update_multiturn_angle();""")
    replace(root,src+"menu_navigation.c","volatile uint8_t studio_local_busy;",
        "volatile uint8_t studio_local_busy;\nextern volatile uint8_t studio_cal_state;")
    replace(root,src+"menu_navigation.c","        studio_local_busy=1;\n        if (RAM32(MENU_BASE+8)) {",
        """        studio_local_busy=1;
        if(studio_cal_state && studio_cal_state<4)return;
        if (RAM32(MENU_BASE+8)) {""")
    # Keep the native enable condition for standalone operations. Remote
    # sweep gate permission is separate and atomically checked; never clear
    # studio_inhibit or enable the ordinary external STEP/DIR path.
    replace(root,src+"calibration_work.c","volatile uint8_t studio_cal_fault;",
        """volatile uint8_t studio_cal_fault,studio_cal_state;
extern volatile uint8_t studio_local_busy;
extern uint32_t studio_hard_fault(void);
__attribute__((used,noinline)) static uint32_t studio_cal_gate(void){
    if(studio_inhibit){
        uint32_t ok;
        __asm__ volatile("cpsid i" ::: "memory");
        ok=studio_cal_state==2 && !studio_hard_fault();
        if(ok){
            RAM32(0x40000c30u)|=0x1000u;
            RAM32(0x40000d30u)|=0x1000u;
        }
        __asm__ volatile("cpsie i" ::: "memory");
        return ok;
    }
    set_timer_output_field();
    return 1;
}""".replace("extern volatile uint8_t studio_local_busy;","extern volatile uint8_t studio_local_busy,studio_inhibit;"))
    replace(root,src+"calibration_work.c","    set_timer_output_field();\n    set_phase_and_value(0, 3000);",
        "    if(!studio_cal_gate())goto stopped;\n    set_phase_and_value(0, 3000);")
    # Stop at the next original knot boundary. The Disable command itself
    # closes output immediately; the foreground then leaves the sweep.
    replace(root,src+"calibration_work.c","    for (unsigned i=0;i<200;i++) {\n        RAM16",
        """    for (unsigned i=0;i<200;i++) {
        if(studio_inhibit && studio_cal_state!=2)goto stopped;
        RAM16""")
    replace(root,src+"calibration_work.c","    for (unsigned i=200;i>0;i--) {\n        calibration_step_reverse();",
        """    for (unsigned i=200;i>0;i--) {
        if(studio_inhibit && studio_cal_state!=2)goto stopped;
        calibration_step_reverse();""")
    replace(root,src+"calibration_work.c","    factory_delay_ms(1200);\n    clock_adc_stop();",
        "    factory_delay_ms(1200);\nstopped:\n    clock_adc_stop();")
    replace(root,src+"calibration_work.c","if(studio_inhibit || RAM8(WORK_RAM(WS_ENCODER_STATUS))==4 || !studio_calibration_valid())",
        "if((studio_inhibit && studio_cal_state!=2) || RAM8(WORK_RAM(WS_ENCODER_STATUS))==4 || !studio_calibration_valid())")
    replace(root,src+"calibration_work.c","    if(magnet_lock||studio_inhibit||studio_trial_active||studio_storage_fault)return 0;",
        "    if(magnet_lock||(studio_inhibit && studio_cal_state!=2)||studio_trial_active||studio_storage_fault)return 0;")
    # Start exactly the same native factory_calibrate entry from the normal
    # foreground, not from the UART ISR. Cancellation admission is atomic.
    path=root/(src+"calibration_work.c")
    with path.open("a",encoding="utf-8") as out:
        out.write("""
__attribute__((used,noinline)) void studio_cal_poll(void){
    if(!studio_cal_state || studio_cal_state>=4)return;
    __asm__ volatile("cpsid i" ::: "memory");
    if(studio_cal_state==1)studio_cal_state=2;
    __asm__ volatile("cpsie i" ::: "memory");
    uint32_t ok=studio_cal_state==2 && factory_calibrate(1);
    factory_resume_control();
    studio_cal_state=ok && studio_cal_state==2?4:5;
    studio_local_busy=0;
}
""")
    replace(root,src+"sysinfo.c","    if(index==0xf2u){",
        "    if(index==0xf1u){extern volatile uint8_t studio_cal_state;return studio_cal_state;}\n    if(index==0xf2u){")
    replace(root,"tools/test_sysinfo.py","  if idx==0xf2:want=w.ram[syms['studio_storage_fault']-BASE]",
        """  if idx==0xf2:want=w.ram[syms['studio_storage_fault']-BASE]
  if idx==0xf1:want=w.ram[syms['studio_cal_state']-BASE]""")
    replace(root,"tools/test_sysinfo.py","if op in ('dsb','isb','dmb','cpsid'):","if op in ('dsb','isb','dmb','cpsid','cpsie'):")
    anchor=" print('PASS: local operation interlock rejects conflicting UART commands but preserves Disable.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Native asynchronous calibration admission, cancellation and foreground
 # dispatch. Model the long sweep callback; separately execute the actual
 # gate helper with the real native gate and fault MMIO.
 cs=syms['studio_cal_state']-BASE
 busy=syms['studio_local_busy']-BASE
 w.ram[owner]=w.ram[latch]=1
 w.ram[0x735]=1;w.ram[0x5e2]=w.ram[0x13]=w.ram[0x649]=w.ram[0x607]=0
 w.ram[0x648]=0;w.ram[magnet]=0;put(w.ram,0x742,65535,2)
 w.ram[syms['studio_storage_fault']-BASE]=0
 w.ram[syms['studio_trial_active']-BASE]=0
 assert command(0x8e,5)==1 and w.ram[cs]==1 and w.ram[busy]==1
 assert command(0x8e,4)==0 and command(0x83,1)==0
 assert command(0x8e,0)==1 and w.ram[cs]==3
 cal=FaultVM(flash,ins,w.ram,{},callbacks={addr('factory_calibrate'):('native cal',lambda v:(_ for _ in ()).throw(AssertionError('cancelled sweep began'))),addr('factory_resume_control'):('off',lambda v:None)})
 cal.execute(addr('studio_cal_poll'));assert cal.ram[cs]==5 and not cal.ram[busy] and cal.ram[latch]==1
 w.ram[cs]=0;w.ram[busy]=0
 assert command(0x8e,5)==1
 def native_cal(v):
  assert v.ram[cs]==2 and v.ram[latch]==1 and v.ram[busy]==1
  v.r[0]=1
 cal=FaultVM(flash,ins,w.ram,{},callbacks={addr('factory_calibrate'):('native cal',native_cal),addr('factory_resume_control'):('off',lambda v:None)})
 cal.execute(addr('studio_cal_poll'));assert cal.calls==['native cal','off']
 assert cal.ram[cs]==4 and not cal.ram[busy] and cal.ram[latch]==1
 cal.ram[syms['studio_cal_fault']-BASE]=0
 cal.ram[0x620]=0
 cal.ram[cs]=2
 for a0 in gates:cal.mmio[a0]=0
 cal.execute(addr('studio_cal_gate'));assert cal.r[0]==1 and all(cal.mmio[a0]&0x1000 for a0 in gates)
 cal.ram[cs]=3
 for a0 in gates:cal.mmio[a0]=0
 cal.execute(addr('studio_cal_gate'));assert cal.r[0]==0 and all(not(cal.mmio[a0]&0x1000) for a0 in gates)
 w.ram[cs]=w.ram[busy]=0
 print('PASS: remote calibration queues the native foreground sweep, blocks conflicting commands, cancels before start and never releases ordinary output inhibit.')
""")
    # Keep native completion callable for the compiled dispatch test.
    replace(root,src+"control_flow.c","void factory_resume_control(void) {",
        "__attribute__((used,noinline)) void factory_resume_control(void) {")
    protected.pop(root/(src+"control_flow.c"))
    for path,old in protected.items():
        if path.read_bytes()!=old:raise RuntimeError("Protected native file changed: "+str(path))
    print("Native current, motion, encoder, startup preparation, peripheral and flash implementations unchanged by calibration extension.")

if __name__=="__main__":apply(pathlib.Path(sys.argv[1]))
