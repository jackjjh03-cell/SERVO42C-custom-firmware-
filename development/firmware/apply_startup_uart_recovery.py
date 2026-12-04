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
    # A cold restart must hold the present position, never restore a
    # previously saved continuous run or initiate automatic origin travel.
    # Keep manual Goto Origin and normal L/H/Hold controls intact.
    rep(src+"startup_prepare.c",'''    if (LIVE->control_mode==2&&LIVE->motion_saved_raw!=65535) {
        RAM32(WORK_RAM(0x061cu))=0;
        RAM8(WORK_RAM(WS_UART_MOTION_STATE))=1;
        RAM32(WORK_RAM(WS_UART_TARGET_LOW))=0;
        RAM32(WORK_RAM(WS_UART_TARGET_HIGH))=0;
        RAM8(WORK_RAM(WS_UART_MOTION_DIRECTION))=(uint8_t)(LIVE->motion_saved_raw>>15);
        RAM16(WORK_RAM(WS_UART_MOTION_SPEED))=LIVE->motion_saved_raw&32767u;
        RAM16(WORK_RAM(0x061au))=(uint16_t)factory_divide(RAM16(WORK_RAM(WS_UART_MOTION_SPEED)), LIVE->microsteps);
        RAM16(WORK_RAM(WS_UART_PULSE_COUNTER))=RAM16(state+2);
        factory_timer_reload(2, 0xfe89);
        factory_timer_start(2);
    }
''',"")
    rep(src+"settings.c","    copy_runtime_settings();\n}\n\n/* Persistent settings transaction.",
        "    LIVE->motion_saved_raw=65535u; /* never restore a previous run at power-on */\n    copy_runtime_settings();\n}\n\n/* Persistent settings transaction.")
    rep(src+"application_ui.c","    if(LIVE->control_mode!=2)origin_return(1);\n","")
    t="tools/test_sysinfo.py"
    anchor=" print('PASS: native serial settings persist and reload in every mode, both standalone and Studio-owned; alternate microsteps and derived scale verified.')"
    rep(t,anchor,anchor+'''
 # Cold reload cancels persisted motion without changing flash.
 board=settings_board(2,0)
 assert setting_packet(board,0x85,[2])==1
 saved=bytearray(board.flash);record=board.read(BASE+4,4)
 for raw in (0,1,127,0x8001,0xfffe):
  put(saved,record+22,raw,2)
  boot=FlashVM(saved,ins,bytearray(8192),{})
  boot.execute(addr('load_or_initialize_settings'))
  assert boot.read(BASE+0x742,2)==65535 and boot.read(BASE+0x6f4+22,2)==65535
  assert boot.ram[0x735]==2 and boot.ram[0x734]==2
  assert not boot.ram[0x13] and not boot.ram[0x5e2] and not boot.operations
  assert bytes(boot.flash)==bytes(saved)
 print('PASS: persisted legacy motion is cancelled at cold reload without modifying flash or EN/mode settings.')''')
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

    # Reject out-of-range indices and SPI data before indexing flash.
    # Preserve the exact valid 14-bit conversion and reuse the existing
    # SPI-timeout shutdown path, including OPEN's encoder independence.
    p=root/(src+"encoder_io.c")
    s=p.read_text()
    a=s.index("__attribute__((used,noinline)) uint32_t factory_read_encoder(void) {")
    b=s.index("/* Retry a zero encoder status",a)
    s=s[:a]+'''__attribute__((used,noinline)) void studio_encoder_fault(void) {
    studio_raw_encoder_sample=0;
    if(LIVE->control_mode){
        RAM8(WORK_RAM(WS_ENCODER_STATUS))=4;
        factory_pause_control();
        fault_indicator_write(1);
    }
}
__attribute__((used,noinline)) uint32_t factory_read_encoder(void) {
    uint32_t hi, lo;
    if (read_pair(&hi, &lo)){
        uint32_t raw=((hi&1023u)<<6)+((lo&65535u)>>2);
        if(raw<CALIBRATION_LUT_ENTRIES){
            studio_raw_encoder_sample=(uint16_t)(raw+1u);
            return raw;
        }
    }
    studio_encoder_fault();
    return 0;
}
'''+s[b:]
    p.write_text(s)
    rep(src+"encoder.c","/* Caller supplies a 14-bit raw encoder reading; no mask in factory code. */",
        "/* Reject invalid encoder indices instead of accessing outside flash. */\nextern void studio_encoder_fault(void);")
    rep(src+"encoder.c","    return *PTR(uint16_t, CALIBRATION_LUT_BASE+raw*2u);",
        "    if(raw>=CALIBRATION_LUT_ENTRIES){studio_encoder_fault();return 0;}\n    return *PTR(uint16_t, CALIBRATION_LUT_BASE+raw*2u);")
    anchor=" print('PASS: compiled encoder SPI success path preserves transaction order and 14-bit angle, including zero.')"
    rep(t,anchor,anchor+'''
 # Invalid SPI register data must not escape the 14-bit encoder range,
 # including arithmetic overflow formerly hidden by a uint16_t cast.
 for mode in (0,1,2):
  for hi,lo in ((256,0),(1,65535),(1023,65535)):
   bad=EncoderVM(flash,ins,bytearray(8192),{g:0x1000 for g in gates})
   bad.ram[0x735]=mode;bad.ram[0x5e2]=1
   bad.rx=[0,hi,0,lo];bad.primask=0
   bad.execute(addr('factory_read_encoder'))
   assert bad.r[0]==0 and bad.mmio[0x40000804]==1 and not bad.primask
   assert bad.ram[0x620]==(4 if mode else 0)
   assert bad.ram[0x5e2]==int(not mode)
   assert all(bool(bad.mmio[g]&0x1000)==(not mode) for g in gates)
 # A separate caller can supply a bad index, even when the SPI transfer
 # was valid. Exercise the actual linked lookup at its boundaries.
 for raw in (16384,65535,0xffffffff):
  bad=VM(flash,ins,bytearray(8192),{g:0x1000 for g in gates})
  bad.ram[0x735]=1;bad.ram[0x5e2]=bad.ram[0xb]=1;bad.r[0]=raw
  bad.execute(addr('encoder_lut_read'))
  assert bad.r[0]==0 and bad.ram[0x620]==4 and not bad.ram[0x5e2]
  assert all(not(bad.mmio[g]&0x1000) for g in gates)
 print('PASS: invalid encoder samples and out-of-range LUT indices shut down closed loop without reading outside flash; OPEN unchanged.')''')

if __name__=="__main__":apply(Path(sys.argv[1]))
