# Energized feedback audit — 0.1.2

The observed failure at sweep knot zero was DMA STAT=5, scale=1336, current results=4095/4095, no measured timing overruns, and pending electrical fault=16. Idle offsets were approximately 2049/2072. The 600-count protection threshold was exceeded on both feedback channels. The first-failure snapshot is not proof of the analog current in amperes. A repeat with gain 286 was reported to fail as well; no second snapshot was available during this review.

## Static comparison with recovered factory firmware

Reference: OpenSERVO42C-Firmware-Decompilation, open-firmware branch, source/src/board_io.c, board_timer_display.c, peripherals.c, startup_prepare.c, motion_state.c, current_feedback.c, motor_math.c, calibration_work.c and boot_validation.c; source/include/workspace_layout.h.

- ADC injected sequence selects channels 8, 9 and 18; DMA base 0x40002490, three words: scale, feedback 1, feedback 2. Current signs match factory: offset2 minus feedback2, feedback1 minus offset1.
- PWM mode 3, period 1200, compare mode 7, timer master/slave fields 0x11/0x220, output enable bit 12, and the per-axis compare polarity match recovered register operations.
- Factory calibration sets gain 286 and commanded axis A 3000; custom firmware used gain 2048 by default with a 100-count request. Lower gain alone did not resolve the reported failure. These quantities do not establish amperes.
- Factory initial power-feedback qualification energizes both winding axes with compares 900/1200 and checks their measured response before geometry/calibration. The custom build validates idle offsets, supply scale, and off-state full-rate acquisition, but has no independently qualified energized feedback response. Copying factory's energized startup without measuring current would not close that validation gap.
- Factory current control resets compares on supply scale below 745 and has different protection behavior; the custom current limit must not be raised or disabled to mask a saturated ADC.

## Remaining blocker

No static review or host register mock can establish why the two actual 12-bit results saturated. Possible causes include supply/ground transients, analog feedback or PWM switching faults, and ADC/DMA coherence under actual switching. A real current probe or current-limited bench supply plus a scope of both current feedback signals and PWM outputs is required. Compare with the controller's own known-good full factory backup if available, preserving board-specific identity and calibration. Stop energized development testing until the power stage and feedback are qualified. Do not reuse another controller's calibration data.

## Scope of this update

Studio reconnect and windowed launcher only; no change to the published MOTOR/BRINGUP images or current protection. No claim of physical motor qualification.

## 0.1.3 follow-up
Startup holding is a one-shot relative Step/Dir arm after a loaded settings record and managed, CRC-verified calibration pass startup checks, physical EN permits motion, and the shaft is stationary with healthy feedback dwell. No automatic arm for legacy, dirty or missing calibration, enabled absolute travel limits, faults or explicit disable. A power-on hold does not establish an absolute mechanical reference. The output remains off during initial commissioning. ADC rail codes (0/4095) explicitly trip regardless of configured threshold. The first electrical failure additionally retains pre-shutdown PWM compare readback and contemporaneous direct ADC registers (not guaranteed the same conversion as DMA). This does not establish the analog cause of saturation or qualify the power stage. Do not use this revision as proof that the motor fault is fixed.

## Physical report — MOTOR 0.1.3, 2026-11-28
The user observed repeat fault 24. First failure reason 12, tick 29797, pending electrical=16, DMA STAT=5, scale=1324, slot1/slot2=4095/4095. Direct injected results at capture were 1324/4095/4095. Pre-close compare readback A0/A1/B0/B1 was 1168/1200/1200/1200: nominal programmed A-axis duty (1200-1168)/1200=2.67%, B command inactive. The first knot had been collected (index 0, wait 0, raw knot 3153); no proof of subsequent step. Current peak 1688 clocks, no reported overruns, zero encoder or ADC transport errors; idle recovered at 1000 samples/s. Host CAL_STOP (43) reply timed out, reconnect succeeded. Drive gain at report was default 2048. These observations corroborate the rail readings but do not establish physical winding current or actual gate waveforms. The rail trip is correct; the electrical root cause is not established. Repeated comparisons confirm the factory and current implementation use the same ADC sequence, trigger bits, PWM compare polarity and core fixed-point transform. Factory energized qualification and hardware-timer scheduling still differ. This exact new unit has no established known-good factory operation baseline. Do not reflash other board's full dump or disable current protection. Establish the unit's own factory baseline and actual electrical behavior before further energized independent-firmware tests. No motor-control binary changes accompany this entry.
