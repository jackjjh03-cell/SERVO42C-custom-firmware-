from pathlib import Path
import sys

def apply(root):
 def r(file,old,new):
  p=root/file;s=p.read_text();assert s.count(old)==1,(file,old);p.write_text(s.replace(old,new))
 r('factory/src/commands.c','if(LIVE->control_mode==2)factory_stop();','if(LIVE->control_mode==2){\n                if(MOTION_MODE==1 && studio_owned)studio_abort_lease();else factory_stop();\n            }')
 # A running lease is renewed by a data write only. Never re-enter the
 # native motion start routine or toggle its timer interrupt gate.
 r('factory/src/commands.c','''               LIVE->motion_saved_raw==65535u && (!MOTION_MODE || (MOTION_MODE==1 && studio_lease_left &&
                MOTION_DIR==(v>>7) && MOTION_SPEED==(v&127u)))){
                TIMER_GATE &= ~TIMER_GATE_MASK;
                studio_lease_left=studio_lease_ticks;motion_command(op,v);result=1;
            }''','''               LIVE->motion_saved_raw==65535u && !studio_inhibit && !CONTROL_ACTIVE && LIVE->protection==1){
                if(MOTION_MODE==1){
                    if(studio_lease_left && MOTION_DIR==(v>>7) && MOTION_SPEED==(v&127u)){
                        studio_lease_left=studio_lease_ticks;
                        result=1;
                    }
                }else if(!MOTION_MODE && studio_lease_ticks){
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
 # Do not let partially programmed/corrupted board calibration become
 # valid merely because both flash flags read 1. Validate at the native
 # load boundary, not in the time-critical ADC or motion interrupt.
 r('factory/src/encoder.c','uint32_t load_calibration_knots(void) {','''extern uint32_t studio_calibration_valid(void);
static uint32_t stored_lut_valid(void){
    if(!studio_calibration_valid())return 0;
    uint16_t low=16383,high=0,want=0;
    unsigned remainder=12;
    for(unsigned i=0;i<200;i++){
        uint16_t raw=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2*i);
        if(raw<low)low=raw;
        if(raw>high)high=raw;
        int16_t error=(int16_t)(RAM16(CALIBRATION_LUT_BASE+2u*raw)-want);
        if(error< -1 || error>1)return 0;
        /* 8192 = 327*25+17. Match the native rounded knot phase
         * without introducing a freestanding compiler division helper. */
        want+=327;remainder+=17;
        if(remainder>=25){remainder-=25;want++;}
    }
    if(low!=RAM16(WORK_RAM(WS_CALIBRATION_WRAP_THRESHOLD)) ||
       high!=RAM16(WORK_RAM(WS_CALIBRATION_META_RAW)))return 0;
    int32_t total=0;
    uint16_t previous=RAM16(CALIBRATION_LUT_BASE+32766u);
    for(unsigned i=0;i<16384;i++){
        uint16_t next=RAM16(CALIBRATION_LUT_BASE+2u*i);
        int32_t delta=(int16_t)(next-previous);
        if(delta== -32768 || (total && delta && ((delta<0)!=(total<0))))return 0;
        total+=delta;previous=next;
    }
    return total==65536 || total== -65536;
}
__attribute__((used,noinline)) uint32_t load_calibration_knots(void) {
    RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=0;
    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=0;
    RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))=0;''')
 r('factory/src/encoder.c','    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=1;',
   '    if(!stored_lut_valid())return 0;\n    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=1;')
if __name__=='__main__':apply(Path(sys.argv[1]))
