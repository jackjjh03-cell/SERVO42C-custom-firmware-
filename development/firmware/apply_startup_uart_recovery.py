#!/usr/bin/env python3
"""Keep motor resume, UART transport, and encoder acquisition independent."""
from pathlib import Path
import sys
from apply_trajectory_research import replace

def apply(root):
    def rep(p,a,b):replace(root,p,a,b)
    src="factory/src/"
    rep(src+"board_io.c","    uint32_t cfg[4];","    uart_disable();\n    uint32_t cfg[4];")
    rep(src+"menu.c","    }else if(was_disabled)factory_apply_uart();",
        "    }else if(was_disabled || (studio_local_busy && !RAM32(WORK_RAM(WS_STARTUP_FLAG)) && !RAM8(WORK_RAM(WS_UART_MOTION_STATE))))factory_apply_uart();")
    # Stop the native loop before touching temporary calibration settings,
    # even when a local FOC drive is already holding. Move the existing
    # UART-only pause earlier and make it unconditional; no new storage.
    rep(src+"calibration_work.c","    uint16_t m=RAM16(WORK_RAM(WS_RUNTIME_SETTINGS)), c=RAM16(WORK_RAM(WS_EXTRA_SETTINGS));",
        "    factory_pause_control();\n    uint16_t m=RAM16(WORK_RAM(WS_RUNTIME_SETTINGS)), c=RAM16(WORK_RAM(WS_EXTRA_SETTINGS));")
    rep(src+"calibration_work.c","        factory_stop();\n        factory_pause_control();\n        display_three_lines","        factory_stop();\n        display_three_lines")
    rep(src+"control_flow.c","    restart_auxiliary_timer();\n    factory_uart_tx_end();","    restart_auxiliary_timer();")
    rep(src+"control_flow.c", "        reset_position_state();\n        /* A serial inhibit",
        "        timer2_pause_irq();\n        clock_adc_stop();\n        clear_timer_output_field();\n        reset_position_state();\n        /* A serial inhibit")
    rep(src+"control_flow.c","        if (LIVE->enable_mode!=2 && read_enable_state()!=RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)))factory_refresh_mode();",'''        if (LIVE->enable_mode!=2 && read_enable_state()!=RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))) {
            if(read_enable_state())RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=1;
            else factory_refresh_mode();
        }''')
    rep(src+"application_flow.c","    RAM32(0x4000580cu)&=~0x400u;\n    RAM32(WORK_RAM(WS_UART_TARGET_LOW))=0;",'''    uint32_t gate=RAM32(0x4000580cu)&0x400u;
    RAM32(0x4000580cu)&=~0x400u;
    RAM32(WORK_RAM(WS_UART_TARGET_LOW))=0;''')
    rep(src+"application_flow.c","    RAM32(0x4000580cu)|=0x400u;\n    RAM16(WORK_RAM(WS_UART_PULSE_COUNTER))","    RAM32(0x4000580cu)|=gate;\n    RAM16(WORK_RAM(WS_UART_PULSE_COUNTER))")
    rep(src+"menu_navigation.c","        studio_local_busy=1;\n        if((studio_cal_state && studio_cal_state<4) || studio_cal_state>=6)return;",
        "        if((studio_cal_state && studio_cal_state<4) || studio_cal_state>=6)return;\n        studio_local_busy=1;")
    rep(src+"encoder.c","    if (RAM16(CALIBRATION_KNOT_VALID)!=1||RAM16(CALIBRATION_LUT_VALID)!=1)return 0;",'''    extern uint32_t studio_calibration_valid(void);
    RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=0;
    RAM32(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=0;
    if (RAM16(CALIBRATION_KNOT_VALID)!=1||RAM16(CALIBRATION_LUT_VALID)!=1)return 0;''')
    rep(src+"encoder.c","    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=1;","    if(!studio_calibration_valid())return 0;\n    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=1;")
    rep(src+"encoder_io.c",'static __attribute__((noinline)) int read_pair(uint32_t *hi, uint32_t *lo) {\n    SPI_SELECT=0;',r'''static __attribute__((noinline)) int read_pair(uint32_t *hi, uint32_t *lo) {
    uint32_t irq_mask;
    __asm__ volatile("mrs %0, primask\n\tcpsid i" : "=r"(irq_mask) :: "memory");
    SPI_SELECT=0;''')
    rep(src+"encoder_io.c",'    SPI_SELECT=1;\n    return 1;\nfailed:\n    SPI_SELECT=1;\n    return 0;',r'''    SPI_SELECT=1;
    __asm__ volatile("msr primask, %0" :: "r"(irq_mask) : "memory");
    return 1;
failed:
    SPI_SELECT=1;
    __asm__ volatile("msr primask, %0" :: "r"(irq_mask) : "memory");
    return 0;''')
    rep("factory/tests/thumb_model.py","  if op in ('sxth','sxtb'):",'''  if op=='mrs' and a[1].lower()=='primask':self.r[r]=getattr(self,'primask',0)
  elif op=='msr' and a[0].lower()=='primask':self.primask=self.val(a[1],p)&1
  elif op=='cpsid' and arg=='i':self.primask=1
  elif op=='cpsie' and arg=='i':self.primask=0
  elif op in ('sxth','sxtb'):''')
    t="tools/test_sysinfo.py"
    rep(t,"  vm2.execute(addr('enable_input_irq'),limit=100000)\n def drive(want):",'''  vm2.execute(addr('enable_input_irq'),limit=100000)
  if vm2.ram[0x12]:
   assert not vm2.ram[0x5e2], 'active EN must not energize from ISR'
   vm2.ram[0x12]=0;refresh_real()
 def drive(want):''')
    rep(t," edge(0);drive(0);assert vm2.ram[0x13]==0 and vm2.ram[0x607]==1",''' edge(0);drive(0);assert vm2.ram[0x13]==0 and vm2.ram[0x607]==1
 assert not(vm2.mmio.get(0x4000580c,0)&0x400),'finite cancellation must not re-enable motion IRQ' ''')
    anchor=" print('PASS: compiled native UART setup and complete RX/TX IRQ replies in OPEN, FOC and UART at all six baud rates.')"
    rep(t,anchor,anchor+'''
 # Verify motor resume leaves the actual UART transmit interrupt running.
 for mode in (0,1,2):
  board=VM(flash,ins,bytearray(8192),{},callbacks={
    addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000))})
  board.ram[0x735]=mode
  board.ram[owner]=board.ram[latch]=1
  put(board.ram,0x73c,115200,4);put(board.ram,0x740,0xe0,2)
  board.execute(addr('factory_apply_uart'))
  def receive_mode_query():
   for byte in (0xe0,0x8d,0,0x6d):
    board.mmio[0x40000010]=1;board.mmio[0x40000000]=byte
    board.execute(addr('uart0_irq'))
   assert board.ram[0x6a9] and board.mmio[0x40000004]&2
  def finish_mode_reply():
   reply=[board.mmio[0x40000000]&255]
   for _ in range(5):
    assert board.mmio[0x40000004]&2
    board.mmio[0x40000010]=2;board.execute(addr('uart0_irq'))
    reply.append(board.mmio[0x40000000]&255)
   board.mmio[0x40000010]=2;board.execute(addr('uart0_irq'))
   assert reply==[0xe0,0,0,0,mode,(0xe0+mode)&255],reply
   assert not board.ram[0x6a9] and board.mmio[0x40000004]&1
  receive_mode_query()
  board.execute(addr('factory_resume_control'),limit=100000)
  assert board.mmio[0x40000004]&2,'motor resume cancelled UART TX with busy parser'
  finish_mode_reply()
  board.ram[0x6a9]=1;board.ram[0x6a8]=4
  board.ram[local_busy]=1;board.r[0]=6
  board.execute(addr('menu_uart_baud'),limit=100000)
  assert not board.ram[0x6a9] and not board.ram[0x6a8]
  receive_mode_query();finish_mode_reply()
  assert board.ram[latch]==1 and not board.ram[0x5e2]
 print('PASS: motor resume preserves in-flight UART replies; local same-baud selection recovers stuck parser in all modes.')''')
    rep(t,"    if op in ('dsb','isb','dmb','cpsid','cpsie'):\n     self.barriers.append(op);return p+size",'''    if op in ('dsb','isb','dmb','cpsid','cpsie'):
     self.barriers.append(op)
     if op=='cpsid':self.primask=1
     if op=='cpsie':self.primask=0
     return p+size''')
    rep(t,"   if a==0x4000080c:self.tx.append(v)",'''   if a==0x4000080c:
    assert self.primask==1,'unprotected SPI transfer'
    self.tx.append(v)''')
    rep(t,"  good.execute(addr('factory_read_encoder'))\n  assert good.r[0]==angle",'''  good.primask=angle&1
  good.execute(addr('factory_read_encoder'))
  assert good.primask==(angle&1),'SPI must restore previous interrupt mask'
  assert good.r[0]==angle''')

if __name__=="__main__":apply(Path(sys.argv[1]))
