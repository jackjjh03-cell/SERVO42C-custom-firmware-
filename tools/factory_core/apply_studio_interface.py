#!/usr/bin/env python3
"""Apply the minimal Studio interface to the pinned factory-derived R02 source.

Retain the factory current/position calculations, ADC/DMA, calibration and
flash layout. Add a volatile PC output inhibit and explicit mode handover.
Extend the compiled UART diagnostic tests for the interface revision.
"""
import argparse
from pathlib import Path

IDENTITY = 0x4F533432  # OS42
ABI = 0x00010002      # interface revision 2; guarded PC mode selection
SOURCE_OLD = "uint32_t sysinfo_read(uint32_t index){\n"
SOURCE_NEW = SOURCE_OLD + """    if(index==0xfeu)return 0x4f533432u;
    if(index==0xfdu)return 0x00010002u;
    if(index==0xfcu){extern volatile uint8_t studio_inhibit;return studio_inhibit;}
"""
TEST_OLD = "  assert value==want,(idx,payload.hex(),hex(want))"
TEST_NEW = """  if idx==0xfe:want=0x4f533432
  if idx==0xfd:want=0x00010002
  if idx==0xfc:want=w.ram[syms["studio_inhibit"]-BASE]
""" + TEST_OLD

# Factory's normal mode refresh can otherwise energize immediately on mode
# selection. Only an explicit PC command sets/releases the volatile inhibit.
# This is a software interlock, not an independent hardware safety circuit.
HELPER_OLD = "extern volatile uint8_t magnet_lock;\nvoid set_timer_output_field(void) {\n    if(magnet_lock)return;"
HELPER_NEW = """extern volatile uint8_t magnet_lock;
volatile uint8_t studio_inhibit;
void set_timer_output_field(void) {
    if(magnet_lock||studio_inhibit)return;"""
ENABLE_OLD = "uint32_t read_enable_state(void) {\n    if(magnet_lock)return 0;"
ENABLE_NEW = "uint32_t read_enable_state(void) {\n    if(magnet_lock||studio_inhibit)return 0;"
DISPATCH_OLD = "    case 0x8D: result=sysinfo_read(v);n=4;break;"
DISPATCH_NEW = DISPATCH_OLD + """
    case 0x8E: {
        extern volatile uint8_t studio_inhibit;
        if(v==0){
            studio_inhibit=1;
            if(LIVE->control_mode==2)factory_stop();
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
            factory_refresh_mode();
            result=1;
        }else if(v<=3 && studio_inhibit && !RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) &&
                 !MOTION_MODE && LIVE->motion_saved_raw==65535u){
            menu_control_mode(v-1);
            RAM8(WORK_RAM(WS_UART_ENABLE_REQUEST))=0;
            result=LIVE->control_mode==v-1;
        }else if(v==4 && studio_inhibit && !MOTION_MODE &&
                 !RAM8(WORK_RAM(WS_MOTION_FEEDBACK)) && !CONTROL_ACTIVE &&
                 LIVE->protection==1 && LIVE->motion_saved_raw==65535u &&
                 !RAM8(WORK_RAM(WS_ORIGIN_RETURN_PENDING)) &&
                 (!LIVE->control_mode ||
                  (RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) &&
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
MOTION_NEW = "    case 0xF6:case 0xFD: if (LIVE->control_mode==2 && !studio_inhibit) {"
DECL_OLD = "#include \"sysinfo.h\""
DECL_NEW = DECL_OLD + "\nextern volatile uint8_t studio_inhibit;"
CAL_OLD = "case 0x80: if (v==0 && LIVE->control_mode)"
CAL_NEW = "case 0x80: if (v==0 && LIVE->control_mode && !studio_inhibit)"

def apply(root):
    changes = (
        (root / "factory/src/sysinfo.c", SOURCE_OLD, SOURCE_NEW),
        (root / "tools/test_sysinfo.py", TEST_OLD, TEST_NEW),
        (root / "factory/src/remaining_helpers.c", HELPER_OLD, HELPER_NEW),
        (root / "factory/src/remaining_helpers.c", ENABLE_OLD, ENABLE_NEW),
        (root / "factory/src/commands.c", DECL_OLD, DECL_NEW),
        (root / "factory/src/commands.c", DISPATCH_OLD, DISPATCH_NEW),
        (root / "factory/src/commands.c", MOTION_OLD, MOTION_NEW),
        (root / "factory/src/commands.c", CAL_OLD, CAL_NEW),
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
