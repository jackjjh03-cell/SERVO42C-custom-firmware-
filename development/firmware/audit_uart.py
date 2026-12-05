#!/usr/bin/env python3
"""UART transport audit: preserve factory framing and hardware configuration.
No changes to motor loops, calibration, or flash record layout.
"""
from pathlib import Path
import sys
from apply_trajectory_research import replace

def apply(root):
    replace(root,"factory/src/sysinfo.c","    if(index==0xf9u){",
        "    if(index==0xe7u)return 0x55415231u; /* UAR1 */\n    if(index==0xf9u){")
    replace(root,"tools/test_sysinfo.py","  if idx==0xed:want=0x52303232",
        "  if idx==0xe7:want=0x55415231\n  if idx==0xed:want=0x52303232")
    # Adjacent startup/stall bytes and calibration halfwords are checked as
    # aligned native words to conserve flash; no readiness check is removed.
    # A local EN=Hold selection in UART is a deliberate request to hold,
    # even after a standalone legacy F3 Disable. Never let a settings write
    # or local menu selection clear PC ownership or its Stop latch.
    replace(root,"factory/src/menu.c","uint32_t menu_enable(uint32_t v) {",
        """extern volatile uint8_t studio_local_busy,studio_owned,studio_inhibit;
extern void factory_refresh_mode(void);
uint32_t menu_enable(uint32_t v) {""")
    replace(root,"factory/src/menu.c","""        RECORD->runtime.enable_mode=(uint8_t)v;
        factory_commit();
    }
    return v;
}""","""        RECORD->runtime.enable_mode=(uint8_t)v;
        factory_commit();
    }
    if(v==2 && LIVE->control_mode==2 && studio_local_busy && !studio_owned &&
       !studio_inhibit && !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
       !RAM8(WORK_RAM(WS_UART_MOTION_STATE)) &&
       !RAM16(WORK_RAM(WS_MOTION_FEEDBACK)) &&
       !RAM8(WORK_RAM(WS_ENCODER_STATUS)) && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) &&
       RAM32(WORK_RAM(WS_CALIBRATION_KNOT_VALID))==0x00010001u && LIVE->motion_saved_raw==65535u){
        menu_control_mode(2);
    }
    return v;
}""")
    # Use the exact supported baud list. Invalid persisted data must not
    # configure a nonsensical divisor or leave the board at an unreachable
    # address. Preserve every valid non-default serial setting.
    replace(root,"factory/src/application_ui.c","__attribute__((used,noinline)) void factory_startup_diagnostics(void) {",
        "extern void studio_uart_defaults(void);\n__attribute__((used,noinline)) void factory_startup_diagnostics(void) {")
    replace(root,"factory/src/menu.c","uint32_t menu_uart_baud(uint32_t v) {",
        """/* Store half rates so the exact baud table fits six halfwords. */
static const uint16_t uart_half_bauds[]={4800,9600,12500,19200,28800,57600};
static unsigned uart_baud_index(uint32_t baud) {
    for(unsigned i=0;i<sizeof(uart_half_bauds)/sizeof(uart_half_bauds[0]);i++)
        if(2u*uart_half_bauds[i]==baud)return i+1;
    return 0;
}
__attribute__((used,noinline)) void studio_uart_defaults(void){
    if(!uart_baud_index(LIVE->uart_baud))LIVE->uart_baud=115200;
    if((unsigned)(LIVE->uart_address-0xe0u)>=10u)LIVE->uart_address=0xe0;
}
uint32_t menu_uart_baud(uint32_t v) {""")
    replace(root,"factory/src/menu.c","""        uint32_t b=LIVE->uart_baud;
        switch (b) {
        case 0:return 0;
        case 9600:return 1;
        case 19200:return 2;
        case 25000:return 3;
        case 38400:return 4;
        case 57600:return 5;
        case 115200:return 6;
        default:LIVE->uart_baud=0;
            return 0;
        }
    }
    uint32_t b=38400;
    switch (v) {
    case 1:b=9600;
        break;
    case 2:b=19200;
        break;
    case 3:b=25000;
        break;
    case 5:b=57600;
        break;
    case 6:b=115200;
        break;
    default:break;
    }
""","""        uint32_t baud=LIVE->uart_baud;
        unsigned index=uart_baud_index(baud);
        if(!index && baud)LIVE->uart_baud=0;
        return index;
    }
    uint32_t b=(v>=1 && v<=6)?2u*uart_half_bauds[v-1]:38400;
""")
    # Local UartBaud Disable is a session-only transport switch. The
    # stored baud/address and motor authorization remain untouched.
    # A reconnect at the existing baud does not require a flash write.
    replace(root,"factory/src/board_io.c","__attribute__((used,noinline)) void factory_apply_uart(void) {",
        "volatile uint8_t studio_uart_disabled;\n__attribute__((used,noinline)) void factory_apply_uart(void) {")
    replace(root,"factory/src/board_io.c","if (magnet_lock || !LIVE->uart_baud)",
        "if (magnet_lock || studio_uart_disabled || !LIVE->uart_baud)")
    replace(root,"factory/src/peripherals.c","void factory_uart_tx_end(void) {",
        "extern volatile uint8_t studio_uart_disabled;\nvoid factory_uart_tx_end(void) {\n    if(studio_uart_disabled)return;")
    replace(root,"factory/src/menu.c","uint32_t menu_uart_baud(uint32_t v) {",
        """extern volatile uint8_t studio_uart_disabled;
extern void uart_disable(void),factory_apply_uart(void);
uint32_t menu_uart_baud(uint32_t v) {
    if(studio_local_busy){
        if(v==QUERY && studio_uart_disabled)return 0;
        if(!v){
            if(!RAM8(WORK_RAM(WS_UART_MOTION_STATE))){
                studio_uart_disabled=1;
                uart_disable();
            }
            return 0;
        }
    }""")
    replace(root,"factory/src/menu.c","    if (LIVE->uart_baud!=b) {",
        """    uint8_t was_disabled=studio_uart_disabled;
    studio_uart_disabled=0;
    if (LIVE->uart_baud!=b) {""")
    replace(root,"factory/src/menu.c","        RECORD->runtime.uart_baud=b;\n        factory_commit();\n    }",
        """        RECORD->runtime.uart_baud=b;
        factory_commit();
    }else if(was_disabled)factory_apply_uart();""")
    # Consume complete foreign frames too. Once an opcode is known, a
    # payload or checksum byte resembling an address is still frame data.
    p=root/"factory/src/uart.c"
    s=p.read_text()
    begin=s.index("void uart_receive_byte(")
    end=s.index("/* UART interrupt service.",begin)
    s=s[:begin]+"""void uart_receive_byte(volatile UartState *u, uint16_t address, uint8_t byte) {
    if(u->ready)return;
    unsigned count=u->count;
    if(!count || count>=8)goto next_address;
    unsigned op=count==1?byte:u->rx[1],n;
    if((op>>4)==3 || op==0xf7)n=3;
    else if((op>>4)==8 || (op>>4)==9 || op==0xf3 || op==0xf6 || op==0xff)n=4;
    else if((op>>4)==0xa)n=5;
    else if(op==0xfd)n=8;
    else goto next_address;
    u->rx[count]=byte;
    u->count=++count;
    if(count==n){
        if(u->rx[0]!=address)u->count=0;
        else if(sum_bytes(u->rx,n-1)==byte)u->ready=1;
        else u->count=byte==address?1:0;
    }
    return;
next_address:
    u->count=0;
    if((unsigned)(byte-0xe0u)<10u){u->rx[0]=byte;u->count=1;}
}
"""+s[end:]
    # Retain the existing model boundary attribute from the LTO pass.
    assert "__attribute__((used,noinline)) void uart_receive_byte(" in s
    p.write_text(s)
    # Tests run the actual compiled UART RX/TX interrupt and original
    # hardware setup; the clock source is modeled at the native boundary.
    anchor=" print('PASS: compiled UART address/argument/checksum collision coverage for Studio commands.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Exhaustive diagnostic selector bytes, including address-valued payload
 # and checksum. Verify malformed packets and foreign address noise cannot
 # reuse stale rx[0] as a valid packet header.
 for address in range(0xe0,0xea):
  for selector in range(256):parse(address,0x8d,[selector])
  parser.ram[0x6a8:0x6bc]=bytes(20)
  def feed(seq):
   for b in seq:
    parser.r[:3]=[BASE+0x6a8,address,b];parser.execute(addr('uart_receive_byte'))
  request=bytes((address,0x8d,0,(address+0x8d)&255))
  feed(bytes((address,0x8d,0,0)))
  assert parser.ram[0x6a9]==0
  feed(request[1:]);assert not parser.ram[0x6a9]
  feed(request);assert parser.ram[0x6a9]==1
  parser.ram[0x6a8:0x6bc]=bytes(20)
  foreign=0xe0 if address!=0xe0 else 0xe1
  feed(bytes((foreign,0x8d,0,(foreign+0x8d)&255)))
  assert not parser.ram[0x6a9]
  feed(request);assert parser.ram[0x6a9]==1
 print('PASS: all 256 diagnostic selectors at E0-E9, invalid checksum recovery and foreign address isolation.')
 # Real compiled factory UART configuration and RX/TX interrupt path.
 # No dispatcher, parser, reply or IRQ callback is substituted.
 for mode in (0,1,2):
  for baud in (9600,19200,25000,38400,57600,115200):
   for address in (0xe0,0xe9):
    transport=VM(flash,ins,bytearray(8192),{},callbacks={
      addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000))})
    transport.ram[0x735]=mode
    put(transport.ram,0x73c,baud,4);put(transport.ram,0x740,address,2)
    transport.execute(addr('studio_uart_defaults'))
    assert int.from_bytes(transport.ram[0x73c:0x740],'little')==baud
    assert int.from_bytes(transport.ram[0x740:0x742],'little')==address
    transport.execute(addr('factory_apply_uart'))
    assert transport.mmio.get(0x40000004,0)&1
    assert transport.mmio.get(0xe000e100,0)&64
    assert transport.mmio.get(0x40000018,0)==48000000//(baud*8)
    # HC32 PA14 selects GPIO input when idle. Only the addressed board
    # selects UART0_TXD output, and the final TX IRQ releases it again.
    assert transport.mmio.get(0x40020c38,0)&7==0
    assert transport.mmio.get(0x40020d00,0)&0x4000
    foreign=0xe0 if address!=0xe0 else 0xe9
    for byte in (foreign,0x8d,address,(foreign+0x8d+address)&255):
     transport.mmio[0x40000010]=1;transport.mmio[0x40000000]=byte
     transport.execute(addr('uart0_irq'))
    assert not transport.ram[0x6aa] and transport.mmio.get(0x40020d00,0)&0x4000
    for selector,value in ((0,mode),(1,baud),(2,address),(0xfe,0x4f533432),(0xe7,0x55415231)):
     body=bytes((address,0x8d,selector))
     frame=body+bytes((sum(body)&255,))
     for byte in frame:
      transport.mmio[0x40000010]=1;transport.mmio[0x40000000]=byte
      transport.execute(addr('uart0_irq'))
     assert transport.mmio.get(0x40020c38,0)&7==2
     assert not transport.mmio.get(0x40020d00,0)&0x4000
     received=[transport.mmio[0x40000000]&255]
     for _ in range(5):
      transport.mmio[0x40000010]=2;transport.execute(addr('uart0_irq'))
      received.append(transport.mmio[0x40000000]&255)
     transport.mmio[0x40000010]=2;transport.execute(addr('uart0_irq'))
     assert transport.mmio.get(0x40020c38,0)&7==0
     assert transport.mmio.get(0x40020d00,0)&0x4000
     expected=bytes((address,))+value.to_bytes(4,'big')
     assert bytes(received)==expected+bytes((sum(expected)&255,)),(mode,baud,address,selector,received)
     assert not transport.ram[0x6a8] and not transport.ram[0x6a9]
     assert transport.ram[0x735]==mode and not transport.ram[0x5e2]
    # Exercise actual factory menu dispatcher with same live setting;
    # it must acknowledge without writing flash or energizing output.
    transport.ram[owner]=transport.ram[latch]=1
    for op,arg in ((0x8a,(9600,19200,25000,38400,57600,115200).index(baud)+1),(0x8b,address-0xe0)):
     body=bytes((address,op,arg))
     for byte in body+bytes((sum(body)&255,)):
      transport.mmio[0x40000010]=1;transport.mmio[0x40000000]=byte
      transport.execute(addr('uart0_irq'))
     received=[transport.mmio[0x40000000]&255]
     for _ in range(2):
      transport.mmio[0x40000010]=2;transport.execute(addr('uart0_irq'))
      received.append(transport.mmio[0x40000000]&255)
     transport.mmio[0x40000010]=2;transport.execute(addr('uart0_irq'))
     assert received==[address,1,(address+1)&255],(mode,baud,address,op,received)
     assert transport.ram[latch]==1 and not transport.ram[0x5e2]
 # Local Hold is an explicit action, not an incidental serial settings
 # write. Exercise real menu_enable and its native refresh. The fixture
 # already has the real reference reset and modeled encoder boundaries.
 local_busy=syms['studio_local_busy']-BASE
 # Earlier storage-failure regression deliberately leaves this fixture
 # faulted. Establish a clean calibrated board before testing Hold.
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
  want=int(not owned and not inhibited and local)
  assert vm2.ram[0x607]==vm2.ram[0x5e2]==want,(owned,inhibited,local)
  assert all(bool(vm2.mmio[a0]&0x1000)==bool(want) for a0 in gates)
  assert vm2.ram[latch]==inhibited
 vm2.ram[local_busy]=0;vm2.ram[latch]=1;refresh_real();verify_off()
 print('PASS: local UART Hold drives the native enable and gate chain, serial settings do not arm it, PC Stop remains latched.')
 # Repair missing or invalid stored transport values without writing flash.
 for baud,address in ((0,0xffff),(12345,0),(0xffffffff,0xe5)):
  transport=VM(flash,ins,bytearray(8192),{})
  put(transport.ram,0x73c,baud,4);put(transport.ram,0x740,address,2)
  transport.execute(addr('studio_uart_defaults'))
  assert int.from_bytes(transport.ram[0x73c:0x740],'little')==115200
  assert int.from_bytes(transport.ram[0x740:0x742],'little')==(address if 0xe0<=address<=0xe9 else 0xe0)
 print('PASS: compiled native UART setup and complete RX/TX IRQ replies in OPEN, FOC and UART at all six baud rates.')
""")

    # Exercise the actual menu callback and UART peripheral, not a simulated
    # disconnect. Disable must not touch drive, request, or inhibit latches.
    replace(root,"tools/test_sysinfo.py",
        " print('PASS: compiled native UART setup and complete RX/TX IRQ replies in OPEN, FOC and UART at all six baud rates.')",
        """ transport=VM(flash,ins,bytearray(8192),{},callbacks={
   addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000))})
 put(transport.ram,0x73c,115200,4);put(transport.ram,0x740,0xe0,2)
 transport.ram[0x735]=2;transport.ram[0x734]=2
 transport.ram[owner]=1;transport.ram[0x5e2]=1;transport.ram[0x607]=1
 transport.ram[syms['studio_local_busy']-BASE]=1
 transport.execute(addr('factory_apply_uart'))
 def baud_menu(v):
  transport.r[0]=v;transport.execute(addr('menu_uart_baud'));return transport.r[0]
 # QUERY is the original menu sentinel 255.
 transport.ram[0x13]=2;baud_menu(0)
 assert transport.mmio.get(0x40000004,0)&1
 transport.ram[0x13]=0
 for gate in (0x40000c30,0x40000d30):transport.mmio[gate]=0x1000
 baud_menu(0)
 assert not transport.mmio.get(0x40000004,0)&3
 assert baud_menu(255)==0
 assert int.from_bytes(transport.ram[0x73c:0x740],'little')==115200
 assert transport.ram[owner]==transport.ram[0x5e2]==transport.ram[0x607]==1 and transport.ram[latch]==0
 assert all(transport.mmio[a]&0x1000 for a in (0x40000c30,0x40000d30))
 transport.execute(addr('factory_apply_uart'))
 assert not transport.mmio.get(0x40000004,0)&3
 baud_menu(6)
 assert transport.mmio.get(0x40000004,0)&1 and baud_menu(255)==6
 assert transport.ram[0x5e2]==transport.ram[0x607]==1
 print('PASS: local UART off/on preserves stationary motor hold and stored baud; active motion cannot disable transport.')
 print('PASS: compiled native UART setup and complete RX/TX IRQ replies in OPEN, FOC and UART at all six baud rates.')""")

if __name__=="__main__":apply(Path(sys.argv[1]))
