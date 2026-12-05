#!/usr/bin/env python3
"""Reject unapproved edits to the pinned R02 factory source.

Compare the actual generated source, not just patch filenames or runtime
vectors. Compiler-only boundary annotations are ignored; original logic in
protected source files must otherwise remain byte-for-byte identical.
"""
import argparse
from pathlib import Path
import re

# Explicit integration exceptions. Do not expand this list for convenience.
# In particular, encoder.c, current_feedback.c, motor_math.c, startup_prepare.c,
# board/clock/timer initialization and the low-level flash driver are protected.
EXCEPTIONS = {
    "src/application_flow.c": "Studio foreground requests and ownership",
    "src/application_ui.c": "Native fault acknowledgement, UI and UART diagnostics during startup faults",
    "src/board_io.c": "UART transport latch, inter-byte timer and magnet-fault diagnostic access",
    "src/boot_validation.c": "Local confirmation before the first phase test with an erased settings journal",
    "src/encoder.c": "Validate stored knots and LUT interpolation, clear stale validity and reject invalid LUT indices",
    "src/peripherals.c": "UART RX re-enable guard only",
    "src/auxiliary_timer.c": "UART-only profiles, leases and completion",
    "src/calibration_work.c": "Native sweep admission, progress, cancellation and flash guard",
    "src/commands.c": "Native UART extensions and admission",
    "src/control_flow.c": "Output interlocks",
    "src/encoder_io.c": "Native SPI error/timeout shutdown",
    "include/factory_layout.h": "Return the outcome of a settings commit",
    "src/interface.c": "Route Restore through the settings journal and report its outcome",
    "src/layout_assets.c": "Exact sine data expansion and byte-identical OLED message sharing",
    "src/layout_startup_data.c": "Match the Restore return type",
    "include/layout_assets.h": "Sine storage declaration",
    "src/link_aliases.c": "Native flash and shutdown error checks",
    "src/menu.c": "Native menu interlock",
    "src/menu_navigation.c": "Local/remote operation interlock",
    "src/motion_controller.c": "Raw torque only; original body independently checked",
    "src/mode_and_position.c": "Cancel old UART motion during mode selection; exact insertion checked",
    "src/origin.c": "Require live output during manual origin motion; exact insertions checked",
    "src/remaining_helpers.c": "Enable and fault guards",
    "src/reset.c": "Exception shutdown and sine initialization",
    "src/settings.c": "Native settings validation, transaction checks and cold-start motion cancellation",
    "src/startup_prepare.c": "Remove stored motion replay, expose startup diagnostics and bypass damaged settings",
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


def audit_oled_messages(original, generated):
    assets = "src/layout_assets.c"
    definition = r'^const char (msg_\w+)\[\] = ("[^"\n]*");$'
    alias = r'^extern const char (msg_\w+)\[sizeof (msg_\w+)\] __attribute__\(\(alias\("\2"\)\)\);$'
    expected = dict(re.findall(definition, normalized(original[assets]), re.M))
    text = normalized(generated[assets])
    constants = re.findall(definition, text, re.M)
    aliases = re.findall(alias, text, re.M)
    stored = dict(constants)
    shared = dict(stored)
    for name, target in aliases:
        shared[name] = stored[target]
    if not aliases or len(constants)+len(aliases) != len(expected) or shared != expected:
        raise AssertionError("OLED message sharing changed the set of text bytes")
    used_paths = [p for name,p in generated.items() if name not in (assets, "include/layout_assets.h")]
    for name, _ in aliases:
        address = r'\bTEXT_ADDR\(\s*'+name+r'\s*\)'
        for path in used_paths:
            if re.search(r'\b'+name+r'\b', re.sub(address, "", normalized(path))):
                raise AssertionError("Shared OLED message is used outside a text address: "+name)
    print("PASS: shared OLED messages retain exact factory text and are used only as text addresses")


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
    audit_oled_messages(a,b)
    boot="src/boot_validation.c"
    boot_native=remove_once(normalized(b[boot]),'''extern uint32_t gpio_read_input_bit(uint32_t, uint32_t);
static __attribute__((noinline)) void wait_setup_button(unsigned released) {
    do {
        while (gpio_read_input_bit(0, 10)!=released) {}
        factory_delay_ms(20);
    } while (gpio_read_input_bit(0, 10)!=released);
}
/* An erased OPEN journal without calibration cannot be distinguished from
 * first commissioning. Require a fresh onboard confirmation before PWM. */
static __attribute__((noinline)) void confirm_initial_setup(void) {
    RAM8(WORK_RAM(WS_MOTION_FEEDBACK))=6;
    display_three_lines(TEXT_ADDR("No config"), TEXT_ADDR("Press ENT"), TEXT_ADDR("To set up"));
    wait_setup_button(1);
    wait_setup_button(0);
    wait_setup_button(1);
    RAM8(WORK_RAM(WS_MOTION_FEEDBACK))=5;
}
''')
    boot_native=remove_once(boot_native,"    if (RAM8(WORK_RAM(WS_MOTION_FEEDBACK))==5)confirm_initial_setup();\n")
    if boot_native!=normalized(a[boot]):
        raise AssertionError("Factory phase feedback changed outside first-setup confirmation")
    # UART-off must never modify the actual motor or peripheral setup.
    # Strip precisely the transport-only additions before comparing.
    board="src/board_io.c"
    board_native=remove_once(normalized(b[board]),"volatile uint8_t studio_uart_disabled;\n")
    guard="if (studio_uart_disabled || !LIVE->uart_baud)"
    if board_native.count(guard)!=1:raise AssertionError("Expected diagnostic UART guard")
    board_native=board_native.replace(guard,"if (magnet_lock || !LIVE->uart_baud)",1)
    board_native=remove_once(board_native,"""    extern void uart_start_rx_timer(void);
    uart_disable();
    uart_start_rx_timer();
""")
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
    encoder_native=remove_once(encoder_native,"""    if(!studio_calibration_valid())return 0;
    extern uint32_t factory_divide(uint32_t,uint32_t);
    uint32_t raw=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+398u);
    uint32_t phase=(199u*8192u+12u)/25u;
    for(unsigned i=0;i<200;i++){
        uint32_t knot=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2u*i);
        uint32_t angle=factory_divide(i*8192u+12u,25u);
        if((uint16_t)(RAM16(CALIBRATION_LUT_BASE+2u*knot)-angle)>1u)return 0;
        int32_t delta=(int16_t)((knot-raw)<<2)>>2;
        uint32_t length=(uint32_t)(delta<0?-delta:delta);
        uint32_t numerator=(length+(delta<0))>>1;
        uint32_t span=(uint16_t)(angle-phase);
        for(unsigned j=1;j<length;j++){
            raw+=(delta<0?-1u:1u);
            numerator+=span;
            int32_t quotient=(int16_t)(RAM16(CALIBRATION_LUT_BASE+2u*(raw&16383u))-phase);
            if(numerator-(uint32_t)(quotient*(int32_t)length)>=length)return 0;
        }
        raw=knot;
        phase=angle;
    }
""")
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
    startup_candidate=remove_once(normalized(b[startup]),"""        extern volatile uint8_t studio_storage_fault;
        extern void studio_uart_defaults(void), factory_apply_uart(void);
        /* Initialize UART before the original ADC and encoder waits.
         * Leave the factory default baud in the first settings record. */
        uint32_t baud=LIVE->uart_baud;
        studio_uart_defaults();
        if(!(RAM32(0x40000004u)&3u))factory_apply_uart();
        if(studio_storage_fault)return 0;
        if(RAM16(RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))+54)!=1)LIVE->uart_baud=baud;
""")
    startup_native=remove_once(startup_native,"        factory_commit();\n")
    startup_candidate=remove_once(startup_candidate,"        if(!factory_commit())return 0;\n")
    if startup_native!=startup_candidate:raise AssertionError("Unexpected startup changes outside audited recovery and motion restoration")
    for filename, original_text, changed_text in (
        ("include/factory_layout.h", "void factory_commit(void);", "uint32_t factory_commit(void);"),
        ("src/layout_startup_data.c", "extern void factory_restore(void);", "extern uint32_t factory_restore(void);"),
        ("src/interface.c", """void factory_restore(void) {
    factory_pause_control();
    factory_flash_erase(SETTINGS_PAGE);
    load_or_initialize_settings();
    factory_commit();
    display_three_lines(TEXT_ADDR(msg_restore_reload), TEXT_ADDR(msg_restore_ok), TEXT_ADDR(msg_restore_blank));
    factory_delay_ms(1200);
}""", """__attribute__((noinline)) uint32_t factory_restore(void) {
    extern void factory_stage_defaults(void);
    factory_pause_control();
    factory_stage_defaults();
    if(!factory_commit())return 0;
    display_three_lines(TEXT_ADDR(msg_restore_reload), TEXT_ADDR(msg_restore_ok), TEXT_ADDR(msg_restore_blank));
    factory_delay_ms(1200);
    return 1;
}"""),
    ):
        if remove_once(normalized(a[filename]),original_text)!=remove_once(normalized(b[filename]),changed_text):
            raise AssertionError("Unexpected source changes outside journal Restore: "+filename)
    motion="src/motion_controller.c"
    if native_motion(normalized(b[motion]))!=normalized(a[motion]):
        raise AssertionError("Factory motion implementation changed outside torque-only hooks")
    print("PASS: native motion body unchanged outside exact torque hooks")
    # Only the specifically approved mode-entry and manual origin guards
    # may differ; the factory coordinate math and origin loop stay intact.
    mode="src/mode_and_position.c"
    mode_native=remove_once(normalized(b[mode]),"""    extern void factory_stop(void);
    if(RAM8(WORK_RAM(WS_UART_MOTION_STATE)))factory_stop();
""")
    if mode_native!=normalized(a[mode]):
        raise AssertionError("Unexpected factory mode/position implementation change")
    origin="src/origin.c"
    origin_native=remove_once(normalized(b[origin]),"""extern uint32_t read_enable_state(void);
extern void factory_refresh_mode(void);
static uint32_t origin_enabled(void) {
    return RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)) && read_enable_state();
}
""")
    guard="        if(!startup && !origin_enabled())goto cancelled;\n"
    if origin_native.count(guard)!=2:raise AssertionError("Missing manual origin travel or settling interlock")
    origin_native=origin_native.replace(guard,"")
    origin_native=remove_once(origin_native,"    if(!startup && !origin_enabled())goto cancelled;\n")
    origin_native=remove_once(origin_native,"cancelled:\n    factory_refresh_mode();\n    return 0;\n")
    if origin_native!=normalized(a[origin]):
        raise AssertionError("Unexpected factory origin implementation change")
    print("PASS: exact mode-entry motion cancellation and manual origin EN guards only")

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
