from pathlib import Path
import sys

def apply(root):
 def r(file,old,new):
  p=root/file;s=p.read_text();assert s.count(old)==1,(file,old);p.write_text(s.replace(old,new))
 r('factory/src/commands.c','if(LIVE->control_mode==2)factory_stop();','if(LIVE->control_mode==2){\n                if(MOTION_MODE==1 && studio_owned)studio_abort_lease();else factory_stop();\n            }')
 # Do not reset output gates or restart the native timer for a renewal.
 r('factory/src/commands.c','studio_lease_left=studio_lease_ticks;motion_command(op,v);result=1;', 'studio_lease_left=studio_lease_ticks;motion_command(op,v);result=1;')
 # Make pending calibration progress reset atomically at admission.
 r('factory/src/commands.c','extern volatile uint8_t studio_cal_state;', 'extern volatile uint8_t studio_cal_state;\nextern volatile uint16_t studio_cal_progress;')
 r('factory/src/commands.c','studio_local_busy=1;studio_cal_state=1;result=1;', 'studio_local_busy=1;studio_cal_progress=0;studio_cal_state=1;result=1;')
 # Use actual native gate shutdown on the lease expiry path, including if the
 # hardware fault has already paused the position loop.
 r('factory/src/auxiliary_timer.c','                studio_cancel_lease();','                studio_cancel_lease();')
 r('factory/src/motion_controller.c','        if(studio_torque_command && mode==2){','        if(studio_torque_command && mode==2 && !FEEDBACK->stalled){')
 # Torque demand is a restricted bench command. Fault protection still
 # applies; excessive encoder movement per motion tick stops the command.
 r('factory/src/motion_controller.c','extern volatile int16_t studio_torque_command;','extern volatile int16_t studio_torque_command;\nextern void studio_abort_lease(void);')
 r('factory/src/motion_controller.c','        POSITION->previous_encoder=POSITION->encoder;', '''        if(studio_torque_command && mode==2 && abs_word((uint32_t)(POSITION->encoder-POSITION->previous_encoder))>512u){
            studio_abort_lease();RAM32(0x40005814u)=0xfeu;return;
        }
        POSITION->previous_encoder=POSITION->encoder;''')
 # Don't change the historical parity vectors when this new feature is off.
 r('factory/src/application_flow.c','if(studio_lease_left || studio_torque_command){','if(studio_lease_left || studio_torque_command || (studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE))==1)){')
 r('tools/test_sysinfo.py',' end=word(0x10,2);assert word(left,2)==0\n w.execute(addr(\'auxiliary_timer_irq\'));assert expired==[1] and word(0x10,2)==end and w.ram[latch]==1',' end_pulse=word(0x10,2);assert word(left,2)==0\n w.execute(addr(\'auxiliary_timer_irq\'));assert expired==[1] and word(0x10,2)==end_pulse and w.ram[latch]==1')
 r('tools/test_sysinfo.py'," print('PASS: native leased velocity/jog, bounded raw torque admission, conflicting-write rejection and calibration knot read.')",''' # Real lease cutoff, not just the admission and ISR callback test.
 cutoff=VM(flash,ins,bytearray(8192),{},callbacks={})
 cutoff.ram[owner]=1;cutoff.ram[0x735]=2;cutoff.ram[0x13]=1;cutoff.ram[0x607]=cutoff.ram[0x5e2]=1
 put(cutoff.ram,left,3,2);put(cutoff.ram,torque,100,2)
 for a0 in gates:cutoff.mmio[a0]=0x1000
 for a0 in compares:cutoff.mmio[a0]=100
 cutoff.execute(addr('studio_abort_lease'),limit=100000)
 assert cutoff.ram[latch]==1 and cutoff.ram[0x5e2]==cutoff.ram[0x607]==cutoff.ram[0x13]==0
 assert all(not(cutoff.mmio.get(a0,0)&0x1000) for a0 in gates)
 assert all((cutoff.mmio.get(a0,0)&65535)==1200 for a0 in compares)
 assert not int.from_bytes(cutoff.ram[left:left+2],'little') and not int.from_bytes(cutoff.ram[torque:torque+2],'little')
 print('PASS: native leased velocity/jog, bounded raw torque admission, conflicting-write rejection, calibration knot read and actual gate shutdown.')''')
if __name__=='__main__':apply(Path(sys.argv[1]))
