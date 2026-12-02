#!/usr/bin/env python3
"""Extend only native UART/auxiliary motion admission; keep recovered current loop.
New motion commands are volatile and expire at the controller, not the PC.
"""
from pathlib import Path
import sys

def replace(root,path,old,new):
    p=root/path;s=p.read_text();assert s.count(old)==1,(path,old);p.write_text(s.replace(old,new))

def apply(root):
    r=lambda path,old,new:replace(root,'factory/src/'+path,old,new)
    declarations='''extern volatile uint16_t studio_lease_ticks,studio_lease_left;
extern volatile int16_t studio_torque_command;
extern void studio_cancel_lease(void);
extern void studio_abort_lease(void);
'''
    r('commands.c','extern volatile uint8_t studio_cal_state;', 'extern volatile uint8_t studio_cal_state;\n'+declarations+'extern uint32_t read_enable_state(void);')
    r('commands.c','    switch (op) {','''    if(studio_owned && MOTION_MODE==1 && !(op==0x8d || (op>=0x30 && op<=0x3a) ||
       op==0x3e || op==0xf6 || op==0xf7 || (op==0x8e && !v))){reply(0,1);return;}
    switch (op) {''')
    r('commands.c','    case 0xA6: {','''    case 0xA0:
        if(studio_owned && LIVE->control_mode==2 && !MOTION_MODE && be16()>=1 && be16()<=2000){
            studio_lease_ticks=be16();result=1;
        }
        break;
    case 0xAA: {
        int16_t demand=(int16_t)be16();
        if(studio_owned && LIVE->control_mode==2 && !MOTION_MODE && !studio_trial_active &&
           studio_lease_ticks && read_enable_state() && RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
           LIVE->motion_saved_raw==65535u && demand && demand>=-1000 && demand<=1000){
            TIMER_GATE &= ~TIMER_GATE_MASK;
            studio_torque_command=demand;studio_lease_left=studio_lease_ticks;
            motion_command(0xf6,0);result=1;
        }
        break;
    }
    case 0xAB:
        if(!MOTION_MODE && LIVE->control_mode && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) && be16()<200){
            result=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2u*be16());n=4;
        }
        break;
    case 0xA6: {''')
    r('commands.c','    case 0xF6:case 0xFD: if (LIVE->control_mode==2 && !studio_inhibit &&','''    case 0xF6:
        if(studio_owned){
            if(LIVE->control_mode==2 && (v&127u) && studio_lease_ticks && !studio_trial_active &&
               !studio_torque_command && read_enable_state() && RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
               LIVE->motion_saved_raw==65535u && (!MOTION_MODE || (MOTION_MODE==1 && studio_lease_left &&
                MOTION_DIR==(v>>7) && MOTION_SPEED==(v&127u)))){
                TIMER_GATE &= ~TIMER_GATE_MASK;
                studio_lease_left=studio_lease_ticks;motion_command(op,v);result=1;
            }
            break;
        }
        __attribute__((fallthrough));
    case 0xFD: if (LIVE->control_mode==2 && !studio_inhibit &&''')
    r('commands.c','    case 0xF7: if (LIVE->control_mode==2) {\n            factory_stop();','    case 0xF7: if (LIVE->control_mode==2) {\n            if(studio_owned && MOTION_MODE==1)studio_abort_lease();\n            else factory_stop();')
    r('commands.c','    case 0xFF: if (LIVE->control_mode==2&&MOTION_MODE==1) {','    case 0xFF: if (!studio_owned && LIVE->control_mode==2&&MOTION_MODE==1) {')
    r('auxiliary_timer.c','extern volatile uint8_t studio_owned,studio_inhibit;','extern volatile uint8_t studio_owned,studio_inhibit;\n'+declarations)
    r('auxiliary_timer.c','                studio_profile.denominator=0;','                studio_profile.denominator=0;\n                studio_cancel_lease();')
    r('auxiliary_timer.c','            else if (mode==1) {\n                uint16_t n=RAM16(step);','''            else if (mode==1 && studio_owned && !studio_lease_left)studio_abort_lease();
            else if (mode==1) {
                if(studio_owned)--studio_lease_left;
                uint16_t n=RAM16(step);''')
    r('motion_controller.c','extern void set_phase_and_value(uint32_t, uint32_t);','extern void set_phase_and_value(uint32_t, uint32_t);\nextern volatile int16_t studio_torque_command;')
    r('motion_controller.c','        if (!FEEDBACK->stalled||!LIVE->protection) {','''        if(studio_torque_command && mode==2){
            /* Bounded experimental native q-axis demand, NOT measured torque.
             * Native encoder/current/PWM processing remains in charge. */
            CONTROL_OUTPUT=(uint32_t)(int32_t)studio_torque_command;
            FEEDBACK->integral=0;
            FEEDBACK->previous_error=FEEDBACK->error;
        }else if (!FEEDBACK->stalled||!LIVE->protection) {''')
    r('application_flow.c','extern uint32_t factory_timer_stop(uint32_t);','''extern uint32_t factory_timer_stop(uint32_t);
extern volatile uint8_t studio_owned,studio_inhibit;
extern void factory_pause_control(void),factory_stop(void);
volatile uint16_t studio_lease_ticks,studio_lease_left;
volatile int16_t studio_torque_command;
/* Called only after gates have closed, or before a new native motion starts. */
void studio_cancel_lease(void){
    if(studio_lease_left || studio_torque_command){
        studio_inhibit=1;
        RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
        RAM8(WORK_RAM(WS_UART_MOTION_STATE))=0;
        RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=0;
    }
    studio_lease_left=0;studio_torque_command=0;
}
__attribute__((used,noinline)) void studio_abort_lease(void){
    studio_inhibit=1;
    RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
    RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=0;
    factory_pause_control();
    factory_stop();
}''')
    r('application_flow.c','    factory_timer_stop(2);\n}', '    factory_timer_stop(2);\n    studio_cancel_lease();\n}')
    r('control_flow.c','extern uint32_t studio_hard_fault(void);','extern uint32_t studio_hard_fault(void);\nextern void studio_cancel_lease(void);')
    r('control_flow.c','        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;\n    }','        RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;\n        studio_cancel_lease();\n    }')
    r('link_aliases.c','void factory_pause_control(void) {','extern void studio_cancel_lease(void);\nvoid factory_pause_control(void) {')
    r('link_aliases.c','    RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;\n}', '    RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))=0;\n    studio_cancel_lease();\n}')
    r('menu_navigation.c','        if(studio_cal_state && studio_cal_state<4)return;','''        if(studio_cal_state && studio_cal_state<4)return;
        extern volatile uint8_t studio_owned;
        if(studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE))==1){studio_local_busy=0;return;}''')
    r('calibration_work.c','volatile uint8_t studio_cal_fault,studio_cal_state;','volatile uint8_t studio_cal_fault,studio_cal_state;\nvolatile uint16_t studio_cal_progress;')
    r('calibration_work.c','    for (unsigned i=0;i<200;i++) {\n        if(studio_inhibit','    studio_cal_progress=0;\n    for (unsigned i=0;i<200;i++) {\n        if(studio_inhibit')
    r('calibration_work.c','        calibration_step_forward();','        calibration_step_forward();\n        studio_cal_progress++;')
    r('calibration_work.c','        RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2*(i-1))=(uint16_t)m;','        RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2*(i-1))=(uint16_t)m;\n        studio_cal_progress++;')
    r('sysinfo.c','    if(index==0xf1u){','''    if(index==0xf0u){extern volatile uint16_t studio_lease_left;return studio_lease_left;}
    if(index==0xefu){extern volatile int16_t studio_torque_command;return (uint16_t)studio_torque_command;}
    if(index==0xeeu){extern volatile uint16_t studio_lease_ticks;return studio_lease_ticks;}
    if(index==0xe8u)return 0x43555231u; /* CUR1: read-only electrical references */
    if(index==0xe9u)return RAM32(WORK_RAM(WS_ADC_OFFSET_CHANNEL_1));
    if(index==0xeau)return RAM32(WORK_RAM(WS_ADC_OFFSET_CHANNEL_2));
    if(index==0xebu)return RAM32(WORK_RAM(WS_ADC_DMA_SAMPLE_RAW));
    if(index==0xedu)return 0x52303232u;
    if(index==0xf5u){extern volatile uint16_t studio_cal_progress;return studio_cal_progress;}
    if(index==0xf6u)return !!(RAM32(0x40000c30u)&0x1000u)|((!!(RAM32(0x40000d30u)&0x1000u))<<1);
    if(index==0xf1u){''')
    t='tools/test_sysinfo.py'
    replace(root,t,"  if idx==0xf1:want=w.ram[syms['studio_cal_state']-BASE]", """  if idx==0xf1:want=w.ram[syms['studio_cal_state']-BASE]
  if idx==0xe8:want=0x43555231
  for selector,offset in ((0xe9,0x6e8),(0xea,0x6e4),(0xeb,0x8e0)):
   if idx==selector:want=int.from_bytes(w.ram[offset:offset+4],'little')
  if idx==0xed:want=0x52303232
  if idx==0xf6:want=0
  for selector,name in ((0xf0,'studio_lease_left'),(0xef,'studio_torque_command'),(0xee,'studio_lease_ticks'),(0xf5,'studio_cal_progress')):
   if idx==selector:
    o=syms[name]-BASE;want=int.from_bytes(w.ram[o:o+2],'little')""")
    replace(root,t," print('PASS: compact native OLED mode/enable, position, following error, pulse and demand display.')", """ print('PASS: compact native OLED mode/enable, position, following error, pulse and demand display.')
 # Lease commands and the original auxiliary pulse counter, including expiry.
 w.ram[owner]=1;w.ram[latch]=0;w.ram[0x735]=2;w.ram[0x5e2]=1;w.ram[0x607]=1
 w.ram[0x13]=w.ram[0x649]=w.ram[0x648]=0;w.ram[0x737]=1;w.ram[0xb]=1;w.ram[0x620]=0
 put(w.ram,0x8dc,1,2);put(w.ram,0x8de,1,2);put(w.ram,0x742,65535,2)
 w.ram[syms['studio_cal_fault']-BASE]=w.ram[syms['studio_trial_active']-BASE]=0
 def cmd16(op,value):
  w.ram[0x6a8:0x6bc]=bytes(20)
  frame=bytes((0xe0,op))+int(value&65535).to_bytes(2,'big')
  w.ram[0x6ab:0x6b0]=frame+bytes((sum(frame)&255,))
  w.execute(addr('uart_dispatch'));return w.ram[0x6b5]
 left=syms['studio_lease_left']-BASE; torque=syms['studio_torque_command']-BASE
 assert command(0xf6,0x81)==0
 assert cmd16(0xa0,2001)==0 and cmd16(0xa0,3)==1
 assert command(0xf6,0x81)==1 and word(left,2)==3
 assert command(0xf6,1)==0 and cmd16(0xaa,100)==0
 assert command(0x83,1)==0 and command(0xff,0xc8)==0
 previous=word(0x10,2)
 w.execute(addr('auxiliary_timer_irq'));assert word(0x10,2)==(previous+1)&65535 and word(left,2)==2
 assert command(0xf6,0x81)==1 and word(left,2)==3
 # Run the native shutdown, mock only the factory timer stop boundary.
 expired=[]
 def expire(v):
  expired.append(1);v.ram[latch]=1;v.ram[0x607]=v.ram[0x13]=v.ram[0x5e2]=0;put(v.ram,left,0,2);put(v.ram,torque,0,2)
 w.callbacks[addr('studio_abort_lease')]=('lease cutoff',expire)
 for _ in range(3):w.execute(addr('auxiliary_timer_irq'))
 end=word(0x10,2);assert word(left,2)==0
 w.execute(addr('auxiliary_timer_irq'));assert expired==[1] and word(0x10,2)==end and w.ram[latch]==1
 w.ram[latch]=0;w.ram[0x5e2]=w.ram[0x607]=1
 assert cmd16(0xaa,1001)==0 and cmd16(0xaa,-100)==1 and word(torque,2)==65436
 assert command(0xf6,0x81)==0 and command(0xf7,0)==1 and w.ram[latch]==1
 # Calibration knot access uses native knots, only while idle.
 put(w.ram,0x748+2*199,12345,2)
 assert cmd16(0xab,199)==0 # 4-byte response low byte is at tx_reverse+1, not a 1-byte ACK
 assert int.from_bytes(bytes(w.ram[0x6b5:0x6b9][::-1]),'big')==12345
 print('PASS: native leased velocity/jog, bounded raw torque admission, conflicting-write rejection and calibration knot read.')""")
    # Correct the expected low byte of a 4-byte query.
    replace(root,t," assert cmd16(0xab,199)==0 # 4-byte response low byte is at tx_reverse+1, not a 1-byte ACK", " cmd16(0xab,199)")

if __name__=='__main__':apply(Path(sys.argv[1]))
