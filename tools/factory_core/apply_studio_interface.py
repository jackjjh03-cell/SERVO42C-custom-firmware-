#!/usr/bin/env python3
"""Apply the minimal Studio interface to the pinned factory-derived R02 source.

Retain the factory current/position calculations, ADC/DMA, calibration and
flash layout. Add a volatile PC output inhibit and explicit mode handover.
Extend the compiled UART diagnostic tests for the interface revision.
"""
import argparse
from pathlib import Path

IDENTITY = 0x4F533432  # OS42
ABI = 0x00010003      # interface revision 3; guarded finite motion
SOURCE_OLD = "uint32_t sysinfo_read(uint32_t index){\n"
SOURCE_NEW = SOURCE_OLD + """    if(index==0xfeu)return 0x4f533432u;
    if(index==0xfdu)return 0x00010003u;
    if(index==0xfcu){extern volatile uint8_t studio_inhibit;return studio_inhibit;}
    if(index==0xfbu){extern volatile uint8_t studio_owned;return studio_owned;}
"""
TEST_OLD = "  assert value==want,(idx,payload.hex(),hex(want))"
TEST_NEW = """  if idx==0xfe:want=0x4f533432
  if idx==0xfd:want=0x00010003
  if idx==0xfc:want=w.ram[syms["studio_inhibit"]-BASE]
  if idx==0xfb:want=w.ram[syms["studio_owned"]-BASE]
""" + TEST_OLD

# Factory's normal mode refresh can otherwise energize immediately on mode
# selection. Only an explicit PC command sets/releases the volatile inhibit.
# This is a software interlock, not an independent hardware safety circuit.
HELPER_OLD = "extern volatile uint8_t magnet_lock;\nvoid set_timer_output_field(void) {\n    if(magnet_lock)return;"
HELPER_NEW = """extern volatile uint8_t magnet_lock;
volatile uint8_t studio_inhibit,studio_owned;
void set_timer_output_field(void) {
    if(magnet_lock||studio_inhibit)return;"""
ENABLE_OLD = "uint32_t read_enable_state(void) {\n    if(magnet_lock)return 0;"
ENABLE_NEW = "uint32_t read_enable_state(void) {\n    if(magnet_lock||studio_inhibit)return 0;"
DISPATCH_OLD = "    case 0x8D: result=sysinfo_read(v);n=4;break;"
DISPATCH_NEW = DISPATCH_OLD + """
    case 0x8E: {
        extern volatile uint8_t magnet_lock;
        if(v==0){
            studio_owned=studio_inhibit=1;
            if(LIVE->control_mode==2)factory_stop();
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
            factory_refresh_mode();
            result=1;
        }else if(v<=3 && studio_inhibit && !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
                 !MOTION_MODE && LIVE->motion_saved_raw==65535u){
            menu_control_mode(v-1);
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
            result=LIVE->control_mode==v-1;
        }else if(v==4 && studio_inhibit && !magnet_lock && !MOTION_MODE &&
                 !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
                 !RAM8(WORK_RAM(WS_MOTION_FEEDBACK)) && !CONTROL_ACTIVE &&
                 LIVE->protection==1 && LIVE->motion_saved_raw==65535u &&
                 !RAM8(WORK_RAM(WS_ORIGIN_RETURN_PENDING)) &&
                 (!LIVE->control_mode ||
                  (!RAM8(WORK_RAM(WS_ENCODER_STATUS)) && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) &&
                   RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))==1 &&
                   RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))==1))){
            studio_inhibit=0;
            if(LIVE->control_mode==2)RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=1;
            RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=1;
            result=1;
        }
        break;
    }"""
MOTION_OLD = "    case 0xF6:case 0xFD: if (LIVE->control_mode==2) {"
MOTION_NEW = """    case 0xF6:case 0xFD: if (LIVE->control_mode==2 && !studio_inhibit &&
            (!studio_owned || (op==0xFD && (v&127u) && !MOTION_MODE && !CONTROL_ACTIVE &&
             RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))))) {"""
DECL_OLD = "#include \"sysinfo.h\""
DECL_NEW = DECL_OLD + "\nextern volatile uint8_t studio_inhibit,studio_owned;"
CAL_OLD = "case 0x80: if (v==0 && LIVE->control_mode)"
CAL_NEW = "case 0x80: if (v==0 && LIVE->control_mode && !studio_inhibit)"

CONTROL_TEST_OLD = " if a.baseline:"
CONTROL_TEST_NEW = """ # Execute compiled PC inhibit/mode/release dispatch against modeled factory
 # callbacks. Validate the actual gate and read-enable functions separately.
 latch=syms['studio_inhibit']-BASE
 owner=syms['studio_owned']-BASE
 magnet=syms['magnet_lock']-BASE
 ram=bytearray(8192)
 def refresh(v):
  assert v.ram[latch]==1
  v.ram[0x5e2]=0
 def stop(v):v.ram[0x13]=0
 def mode(v):
  assert v.ram[latch]==1
  v.ram[0x735]=v.r[0]
  v.ram[0x607]=1 # original CR_UART path can set request
 callbacks={addr('factory_start_reply'):('reply',lambda v:None),
            addr('factory_refresh_mode'):('refresh',refresh),
            addr('factory_stop'):('stop',stop),
            addr('menu_control_mode'):('mode',mode)}
 w=VM(flash,ins,ram,{},callbacks=callbacks)
 put(w.ram,0x740,0xe0,2);w.ram[0x735]=2;w.ram[0x737]=1
 put(w.ram,0x742,65535,2);w.ram[0x5e2]=1;w.ram[0x13]=1
 def command(op,arg):
  w.ram[0x6a8:0x6bc]=bytes(20)
  w.ram[0x6ab:0x6af]=bytes((0xe0,op,arg,(0xe0+op+arg)&255))
  w.execute(addr('uart_dispatch'))
  return w.ram[0x6b5]
 assert command(0x8e,2)==0 and w.ram[latch]==0
 assert command(0x8e,0)==1 and w.ram[owner]==1 and w.ram[latch]==1 and w.ram[0x5e2]==0 and w.ram[0x13]==0
 w.execute(addr('read_enable_state'));assert w.r[0]==0
 w.mmio[0x40000c30]=0;w.mmio[0x40000d30]=0
 w.execute(addr('set_timer_output_field'))
 assert w.mmio[0x40000c30]==0 and w.mmio[0x40000d30]==0
 assert command(0xf6,1)==0
 assert command(0x80,0)==0
 assert command(0x8e,2)==1 and w.ram[0x735]==1 and w.ram[0x607]==0
 assert command(0x8e,4)==0 and w.ram[latch]==1 # missing calibration
 w.ram[0xb]=1;put(w.ram,0x8dc,1,2);put(w.ram,0x8de,1,2)
 w.ram[magnet]=1
 assert command(0x8e,4)==0 and w.ram[latch]==1
 w.ram[magnet]=0;w.ram[0x649]=1
 assert command(0x8e,4)==0 and w.ram[latch]==1
 w.ram[0x649]=0
 assert command(0x8e,3)==1 and w.ram[0x735]==2 and w.ram[0x607]==0
 assert command(0x8e,4)==1 and w.ram[latch]==0 and w.ram[0x607]==1
 # The real finite dispatcher must reject motion before enable and while busy.
 assert w.ram[owner]==1
 assert command(0xf6,1)==0 and command(0xfd,1)==0
 w.ram[0x5e2]=1;w.ram[0x13]=2
 assert command(0xfd,1)==0 and w.ram[0x13]==2
 w.ram[0x13]=0
 assert command(0xf6,1)==0
 assert command(0xfd,0)==0
 # Exercise native finite movement, not just command rejection. Hardware
 # timer start/reload are modeled; pulse progression is the real compiled ISR.
 w.callbacks[addr('factory_timer_reload')]=('reload',lambda v:None)
 w.callbacks[addr('factory_timer_start')]=('start',lambda v:None)
 w.callbacks[addr('timer_test_flag')]=('flag',lambda v:v.r.__setitem__(0,1))
 w.callbacks[addr('timer_clear_flag')]=('clear',lambda v:v.r.__setitem__(0,0))
 notifications=[]
 w.callbacks[addr('uart_start_reply')]=('notice',lambda v:notifications.append(1))
 def finite(direction,count,speed=3):
  w.ram[0x6a8:0x6bc]=bytes(20)
  frame=bytes((0xe0,0xfd,(128 if direction else 0)|speed))+count.to_bytes(4,'big')
  frame+=bytes((sum(frame)&255,))
  w.ram[0x6ab:0x6b3]=frame
  w.execute(addr('uart_dispatch'))
  return w.ram[0x6b5]
 def word(offset,n=4):return int.from_bytes(w.ram[offset:offset+n],'little')
 def set_position(value):
  put(w.ram,0x680,value&0xffffffff,4)
  put(w.ram,0x684,(value>>32)&0xffffffff,4)
 def target():return word(0x610)|(word(0x614)<<32)
 # Forward crossing the low-word boundary, including 16-bit pulse wrap.
 w.ram[0x5e2]=1;w.ram[0x13]=0
 set_position(0xfffffffe);put(w.ram,0x64a,65534,2)
 assert finite(True,5)==1 and target()==0x100000003 and word(0x618,2)==3
 assert w.ram[0x13]==2
 w.execute(addr('auxiliary_timer_irq'))
 assert word(0x10,2)==1
 set_position(0x100000001)
 w.execute(addr('auxiliary_timer_irq'))
 assert word(0x10,2)==3
 set_position(0x100000003)
 for _ in range(50):w.execute(addr('auxiliary_timer_irq'))
 assert w.ram[0x13]==0 and not notifications
 # Reverse crossing low-word underflow, exact end clipping.
 set_position(0x100000001);put(w.ram,0x64a,1,2)
 assert finite(False,5)==1 and target()==0xfffffffc
 w.execute(addr('auxiliary_timer_irq'));assert word(0x10,2)==65534
 set_position(0xfffffffe)
 w.execute(addr('auxiliary_timer_irq'));assert word(0x10,2)==65532
 set_position(0xfffffffc)
 for _ in range(50):w.execute(addr('auxiliary_timer_irq'))
 assert w.ram[0x13]==0 and not notifications
 # Unowned legacy sessions retain the original unsolicited completion.
 w.ram[owner]=0;set_position(123);assert finite(True,2)==1
 set_position(125);put(w.ram,0x18,0,4)
 for _ in range(50):w.execute(addr('auxiliary_timer_irq'))
 assert w.ram[0x13]==0 and len(notifications)==1
 print('PASS: factory-core native finite dispatch, signed target/pulse wrap, end clipping and legacy/Studio completion behavior.')
""" + CONTROL_TEST_OLD

# Keep the stock OLED menu and live motor/settings pages. Move duplicate
# custom static build/CPU information off the MCU to recover flash.
OLED_OLD = "    }else if(category==6){\n#ifdef SYSINFO_PROFILE\n        text(rows[0],\"Flash 64K\");text(rows[1],\"RAM 8K\");\n#else\n        if(!page){text(rows[0],\"Flash 64K\");number(rows[1],\"App\",(uint32_t)(uintptr_t)&__app_flash_end,0);number(rows[2],\"Free\",0x7a00u-(uint32_t)(uintptr_t)&__app_flash_end,0);}\n        else{text(rows[0],\"RAM 8K\");number(rows[1],\"Stk\",(uint32_t)(uintptr_t)&__stack_budget,0);number(rows[2],\"Work\",WS_TOTAL_BYTES,0);}\n#endif\n    }else if(category==7){\n        number(rows[0],\"Part\",(RAM32(0xe000ed00u)>>4)&0xfffu,0);number(rows[1],\"Div\",1u<<((RAM32(0x40002000u)>>8)&7u),0);number(rows[2],\"Src\",(RAM32(0x40002000u)>>5)&7u,0);\n"
OLED_NEW = "    }else if(category==6||category==7){\n        text(rows[0],\"See Studio\");\n        text(rows[1],\"Build info\");\n"
HARDWARE_OLD = "        text(rows[0],\"HC32L130\");text(rows[1],\"Cortex M0+\");number(rows[2],\"MHz\",factory_divide(RAM32(WORK_RAM(0)),1000000u),0);"
HARDWARE_NEW = "        text(rows[0],\"HC32L130\");text(rows[1],\"Cortex M0+\");text(rows[2],\"See Studio\");"

# Keep the legacy completion notification outside Studio ownership. Studio
# polls native motion state and cannot mistake unsolicited completion for a reply.
AUX_DECL_OLD = "extern void uart_start_reply(void);"
AUX_DECL_NEW = AUX_DECL_OLD + "\nextern volatile uint8_t studio_owned;"
AUX_OLD = "            if (RAM32(count)==25) {"
AUX_NEW = "            if (RAM32(count)==25 && !studio_owned) {"
UART_DECL_OLD = '#include "firmware_api.h"'
UART_DECL_NEW = UART_DECL_OLD + "\nextern volatile uint8_t studio_owned;"
UART_OLD = "if (RAM8(WORK_RAM(WS_UART_MOTION_STATE))==2 && (UART->rx[1]==0xFD || UART->rx[1]==0xF6))"
UART_NEW = "if (!studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE))==2 && (UART->rx[1]==0xFD || UART->rx[1]==0xF6))"

CREDITS_OLD = "        if(!page){text(rows[0],\"Open\");text(rows[1],\"SERVO42C\");text(rows[2],\"Firmware\");}\n        else{text(rows[0],\"Decomp.\");\n#ifdef SYSINFO_PROFILE\n            text(rows[1],\"ProfileR02\");\n#else\n            text(rows[1],\"Custom R02\");\n#endif\n            text(rows[2],\"V1.1.3\");}"
CREDITS_NEW = "        text(rows[0],\"Open\");\n        text(rows[1],\"SERVO42C\");\n        text(rows[2],\"Core ABI3\");"

def apply(root):
    changes = (
        (root / "factory/src/sysinfo.c", SOURCE_OLD, SOURCE_NEW),
        (root / "factory/src/sysinfo.c", OLED_OLD, OLED_NEW),
        (root / "factory/src/sysinfo.c", HARDWARE_OLD, HARDWARE_NEW),
        (root / "factory/src/sysinfo.c", CREDITS_OLD, CREDITS_NEW),
        (root / "tools/test_sysinfo.py", TEST_OLD, TEST_NEW),
        (root / "tools/test_sysinfo.py", CONTROL_TEST_OLD, CONTROL_TEST_NEW),
        (root / "factory/src/remaining_helpers.c", HELPER_OLD, HELPER_NEW),
        (root / "factory/src/remaining_helpers.c", ENABLE_OLD, ENABLE_NEW),
        (root / "factory/src/commands.c", DECL_OLD, DECL_NEW),
        (root / "factory/src/commands.c", DISPATCH_OLD, DISPATCH_NEW),
        (root / "factory/src/commands.c", MOTION_OLD, MOTION_NEW),
        (root / "factory/src/commands.c", CAL_OLD, CAL_NEW),
        (root / "factory/src/auxiliary_timer.c", AUX_DECL_OLD, AUX_DECL_NEW),
        (root / "factory/src/auxiliary_timer.c", AUX_OLD, AUX_NEW),
        (root / "factory/src/uart.c", UART_DECL_OLD, UART_DECL_NEW),
        (root / "factory/src/uart.c", UART_OLD, UART_NEW),
    )
    # Validate both pinned-source anchors before touching any file.
    pending = {}
    for path, old, new in changes:
        content = pending.get(path)
        if content is None:content = path.read_text(encoding="utf-8")
        if content.count(old) != 1 or new in content:
            raise ValueError("Unexpected or already modified factory source: " + str(path))
        pending[path] = content.replace(old, new, 1)
    for path, content in pending.items():
        path.write_text(content, encoding="utf-8")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    apply(parser.parse_args().source)
