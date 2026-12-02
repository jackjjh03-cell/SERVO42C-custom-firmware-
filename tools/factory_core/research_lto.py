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
optional={"studio_limit_rebase","studio_limit_check"}
control={"motion_timer_irq","factory_multiply64","factory_scaled_position",
    "factory_read_encoder","encoder_lut_read","pause_control_chain","clear_timer_output_field","reset_compare_values",
    "current_adc_irq","factory_irq_config","factory_calibrate","factory_menu_goto_origin"}
if (root/"factory/src/studio_trial.c").exists():
    control.update({"select_settings_record","factory_flash_halfword","factory_flash_erase","flash_program_halfword","flash_erase_page","clock_adc_set_bit19","factory_aux_start","timer2_resume_irq","factory_aux_stop","timer2_pause_irq","clock_adc_stop"})
# Only ABI 5 needs these extra hooks; do not perturb the verified ABI 3 size comparison.
if (root/"factory/src/factory_limits.c").exists():boundaries.update(optional|control)
if (root/"factory/src/factory_profile.c").exists():boundaries.update(control)
# Preserve the original encoder sampling and calibration commit boundaries
# for the complete R02 sweep test; no change to their source bodies.
if (root/"factory/src/calibration_work.c").read_text().find("studio_cal_poll")>=0:
    boundaries.update({"encoder_trimmed_mean","calibration_record_bounds","factory_apply_uart","uart_configure","peripheral_clock_frequency","load_or_initialize_settings","menu_microsteps"})
found=set()
for path in (root/"factory/src").glob("*.c"):
    body=path.read_text()
    for name in sorted(boundaries):
        pattern=r"(?m)^(?:__attribute__\(\(noinline\)\)\s+)?(?P<ret>(?:void|uint64_t|uint32_t|uint16_t|uint8_t|int32_t)\s+)"+name+r"\s*\([^;{}]*\)\s*\{"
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
if variant=="control-native-lto":native={"runtime_memory.c","arithmetic_runtime.c","current_feedback.c","motion_controller.c","motor_math.c","encoder_io.c"}
if variant=="control-irq-native-lto":native={"runtime_memory.c","current_feedback.c","motion_controller.c","encoder_io.c"}
if variant=="control-irq-math-lto":native={"runtime_memory.c","current_feedback.c","motion_controller.c"}
with (root/"CMakeLists.txt").open("a") as out:
    for name in sorted(native):
        out.write('\nset_source_files_properties("${VARIANT_DIR}/src/'+name+'" PROPERTIES COMPILE_OPTIONS "-fno-lto")\n')
