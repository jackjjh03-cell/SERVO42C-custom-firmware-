#!/usr/bin/env python3
"""Reject unapproved edits to the pinned R02 factory source.

Compare the actual generated source, not just patch filenames or runtime
vectors. Compiler-only boundary annotations are ignored; original logic in
protected source files must otherwise remain byte-for-byte identical.
"""
import argparse
from pathlib import Path

# Explicit integration exceptions. Do not expand this list for convenience.
# In particular, encoder.c, current_feedback.c, motor_math.c, startup_prepare.c,
# board/clock/timer initialization and the low-level flash driver are protected.
EXCEPTIONS = {
    "src/application_flow.c": "Studio foreground requests and ownership",
    "src/application_ui.c": "Native fault acknowledgement and UI",
    "src/board_io.c": "UART transport disable latch and explicit parser reset",
    "src/encoder.c": "Validate stored knots, clear stale calibration validity and reject invalid LUT indices",
    "src/peripherals.c": "UART RX re-enable guard only",
    "src/auxiliary_timer.c": "UART-only profiles, leases and completion",
    "src/calibration_work.c": "Native sweep admission, progress, cancellation and flash guard",
    "src/commands.c": "Native UART extensions and admission",
    "src/control_flow.c": "Output interlocks",
    "src/encoder_io.c": "Native SPI error/timeout shutdown",
    "src/layout_assets.c": "Exact sine data expansion at startup",
    "include/layout_assets.h": "Sine storage declaration",
    "src/link_aliases.c": "Native flash and shutdown error checks",
    "src/menu.c": "Native menu interlock",
    "src/menu_navigation.c": "Local/remote operation interlock",
    "src/motion_controller.c": "Raw torque only; original body independently checked",
    "src/mode_and_position.c": "Cancel old UART motion during mode selection; exact insertion checked",
    "src/origin.c": "Require UART enable during legacy origin motion; exact insertions checked",
    "src/remaining_helpers.c": "Enable and fault guards",
    "src/reset.c": "Exception shutdown and sine initialization",
    "src/settings.c": "Native settings transaction checks and cold-start motion cancellation",
    "src/startup_prepare.c": "Remove only the legacy automatic UART-motion restoration block",
    "src/sysinfo.c": "Read-only diagnostics",
    "src/telemetry.c": "OLED presentation",
    "src/uart.c": "Native frame length, checksum, resynchronization and Studio-owned completion handling",
    "layout.ld": "RAM table placement and stack budget",
}
ADDED = {"src/factory_profile.c", "include/factory_profile.h", "src/studio_trial.c"}


def normalized(path):
    return path.read_text(encoding="utf-8").replace("__attribute__((used,noinline)) ", "")


def remove_once(text, fragment):
    if text.count(fragment) != 1:
        raise AssertionError("Expected exact torque-only extension: " + fragment[:80])
    return text.replace(fragment, "", 1)


def native_motion(text):
    text = remove_once(text, "extern volatile int16_t studio_torque_command;\n")
    text = remove_once(text, "extern void studio_abort_lease(void);\n")
    text = remove_once(text, """        if(studio_torque_command && mode==2 && abs_word((uint32_t)(POSITION->encoder-POSITION->previous_encoder))>512u){
            CONTROL_OUTPUT=0;studio_abort_lease();RAM32(0x40005814u)=0xfeu;return;
        }
""")
    torque = """        if(studio_torque_command && mode==2){
            /* Do not fall through to position PID after a torque fault. */
            if(FEEDBACK->stalled || LIVE->protection!=1){
                CONTROL_OUTPUT=0;studio_abort_lease();
                RAM32(0x40005814u)=0xfeu;return;
            }
            /* Bounded experimental native q-axis demand, NOT measured torque.
             * Native encoder/current/PWM processing remains in charge. */
            CONTROL_OUTPUT=(uint32_t)(int32_t)studio_torque_command;
            FEEDBACK->integral=0;
            FEEDBACK->previous_error=FEEDBACK->error;
        }else if (!FEEDBACK->stalled||!LIVE->protection) {"""
    if text.count(torque) != 1:
        raise AssertionError("Unexpected change to torque or native position-control boundary")
    return text.replace(torque, "        if (!FEEDBACK->stalled||!LIVE->protection) {", 1)


def inputs(root):
    return {str(p.relative_to(root)):p for sub in ("src","include")
            for p in (root/sub).rglob("*") if p.is_file()} | {"layout.ld":root/"layout.ld"}


def audit(original, generated):
    a,b=inputs(original),inputs(generated)
    if set(a)-set(b):
        raise AssertionError("Missing factory files: "+str(sorted(set(a)-set(b))))
    if set(b)-set(a)!=ADDED:
        raise AssertionError("Unexpected added files: "+str(sorted(set(b)-set(a))))
    unknown=set(EXCEPTIONS)-set(a)
    if unknown:
        raise AssertionError("Unknown exception: "+str(sorted(unknown)))
    changed=[]
    for name in sorted(a):
        old,new=normalized(a[name]),normalized(b[name])
        if old==new:
            continue
        if name not in EXCEPTIONS:
            raise AssertionError("Protected factory source changed: "+name)
        changed.append(name)
        print("Approved boundary:",name,"—",EXCEPTIONS[name])
    # UART-off must never modify the actual motor or peripheral setup.
    # Strip precisely the transport-only additions before comparing.
    board="src/board_io.c"
    board_native=remove_once(normalized(b[board]),"volatile uint8_t studio_uart_disabled;\n")
    board_native=remove_once(board_native,"studio_uart_disabled || ")
    if board_native.count("    uart_disable();\n    uint32_t cfg[4];") != 1:raise AssertionError("Expected UART reinitialization")
    board_native=board_native.replace("    uart_disable();\n    uint32_t cfg[4];","    uint32_t cfg[4];",1)
    if board_native!=normalized(a[board]):
        raise AssertionError("Unexpected change outside UART disable latch")
    peripheral="src/peripherals.c"
    peripheral_native=remove_once(normalized(b[peripheral]),"extern volatile uint8_t studio_uart_disabled;\n")
    peripheral_native=remove_once(peripheral_native,"    if(studio_uart_disabled)return;\n")
    if peripheral_native!=normalized(a[peripheral]):
        raise AssertionError("Unexpected change outside UART receive re-enable guard")
    encoder="src/encoder.c"
    encoder_native=remove_once(normalized(b[encoder]),"""    extern uint32_t studio_calibration_valid(void);
    RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=0;
    RAM32(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=0;
""")
    encoder_native=remove_once(encoder_native,"    if(!studio_calibration_valid())return 0;\n")
    encoder_native=remove_once(encoder_native,"    if(raw>=CALIBRATION_LUT_ENTRIES){studio_encoder_fault();return 0;}\n")
    old_comment="/* Caller supplies a 14-bit raw encoder reading; no mask in factory code. */"
    new_comment="/* Reject invalid encoder indices instead of accessing outside flash. */\nextern void studio_encoder_fault(void);"
    if encoder_native.count(new_comment)!=1:raise AssertionError("Missing guarded encoder declaration")
    encoder_native=encoder_native.replace(new_comment,old_comment,1)
    if encoder_native!=normalized(a[encoder]):raise AssertionError("Unexpected encoder implementation change")
    startup="src/startup_prepare.c"
    startup_native=remove_once(normalized(a[startup]),'''    if (LIVE->control_mode==2&&LIVE->motion_saved_raw!=65535) {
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
''')
    if startup_native!=normalized(b[startup]):raise AssertionError("Unexpected startup changes outside automatic motion restoration")
    motion="src/motion_controller.c"
    if native_motion(normalized(b[motion]))!=normalized(a[motion]):
        raise AssertionError("Factory motion implementation changed outside torque-only hooks")
    print("PASS: native motion body unchanged outside exact torque hooks")
    # Only the specifically approved mode-entry and UART origin guards
    # may differ; the factory coordinate math and origin loop stay intact.
    mode="src/mode_and_position.c"
    mode_native=remove_once(normalized(b[mode]),"""    extern void factory_stop(void);
    if(RAM8(WORK_RAM(WS_UART_MOTION_STATE)))factory_stop();
""")
    if mode_native!=normalized(a[mode]):
        raise AssertionError("Unexpected factory mode/position implementation change")
    origin="src/origin.c"
    origin_native=remove_once(normalized(b[origin]),"    extern uint32_t read_enable_state(void);\n")
    origin_native=remove_once(origin_native,"        if(LIVE->control_mode==2 && !read_enable_state())return 0;\n")
    if origin_native!=normalized(a[origin]):
        raise AssertionError("Unexpected factory origin implementation change")
    print("PASS: exact mode-entry motion cancellation and UART origin EN guards only")

    # Neither a silent reduction of the factory Ma interface nor an
    # unqualified extension beyond this image is acceptable.
    for source in (a,b):
        commands=normalized(source["src/commands.c"])
        if "case 0x83: MENU(menu_current, 12);" not in commands:
            raise AssertionError("Pinned factory OPEN Ma UART range changed")
        menu=normalized(source["src/menu.c"])
        for fragment in ("uint32_t current=v*200u;", "RECORD->motor.half_current_raw=(uint16_t)(v*100u);"):
            if fragment not in menu:raise AssertionError("Factory Ma setting scaling changed")
    print("PASS: factory Ma UART range and stored current scaling preserved")
    print("PASS: factory source preservation; {} unchanged files, {} changed integration boundaries, {} new extension files".format(len(a)-len(changed),len(changed),len(ADDED)))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("generated",type=Path)
    args=p.parse_args()
    audit(args.original,args.generated)
