"""Research only: keep factory IRQ boundaries and model callbacks testable with LTO."""
import pathlib,re,sys
root=pathlib.Path(sys.argv[1])
variant=sys.argv[2]
native={"runtime_memory.c","arithmetic_runtime.c","current_feedback.c","motion_controller.c",
        "motor_math.c","encoder_io.c","clock_adc_config.c","peripherals.c","register_helpers.c",
        "auxiliary_timer.c","uart.c","remaining_helpers.c","mode_and_position.c","encoder.c",
        "board_io.c","board_startup.c","link_aliases.c"}
boundaries={"gpio_read_input_bit","display_three_lines","initialize_factory_data","menu_poll_buttons",
    "fault_indicator_write","factory_oled_command","update_multiturn_angle","reset_position_state",
    "step_input_enable","factory_refresh_mode","factory_delay_ms","render_telemetry",
    "sysinfo_open","sysinfo_cancel","factory_start_reply","uart_receive_byte","uart_dispatch",
    "read_enable_state","set_timer_output_field","factory_stop","menu_control_mode",
    "factory_timer_reload","factory_timer_start","timer_test_flag","timer_clear_flag",
    "uart_start_reply","auxiliary_timer_irq","factory_foreground_ui"}
found=set()
for path in (root/"factory/src").glob("*.c"):
    body=path.read_text()
    for name in sorted(boundaries):
        pattern=r"(?m)^(?P<ret>(?:void|uint32_t|uint8_t|int32_t)\s+)"+name+r"\s*\([^;{}]*\)\s*\{"
        def decorate(m):
            found.add(name)
            return "__attribute__((used,noinline)) "+m[0]
        body=re.sub(pattern,decorate,body)
    path.write_text(body)
if found!=boundaries:
    raise RuntimeError("Missing model boundary: "+str(boundaries-found))
# Compile the hardware-facing files at their native non-LTO settings.
# The aggressive research variant leaves only the memory helper native.
if variant=="boundary-lto":native={"runtime_memory.c"}
with (root/"CMakeLists.txt").open("a") as out:
    for name in sorted(native):
        out.write('\nset_source_files_properties("${VARIANT_DIR}/src/'+name+'" PROPERTIES COMPILE_OPTIONS "-fno-lto")\n')
