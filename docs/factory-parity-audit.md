# Factory settings coverage and commissioning audit

Compared with `OpenSERVO42C-Firmware-Decompilation/development/factory/src/menu.c`, `settings.c`, `calibration_work.c`, `current_feedback.c`, `motor_math.c`, `startup_prepare.c`, `control_flow.c`, and `motion_controller.c`. These are recovered implementations, not a substitute for the original binary and a powered bench test.

## Factory settings

| Factory setting | MOTOR Studio equivalent | Status |
| --- | --- | --- |
| Motor type (0.9° / 1.8°) | Drive geometry 50 / 25 | Editable |
| Microsteps, alternate microstep value | Drive microsteps 1–256 (arbitrary values) | Editable; no separate alternate slot |
| Direction | Drive direction | Editable |
| EN L / H / Hold | Drive enable mode | Editable; explicit Arm/inhibit retained |
| CR_OPEN / CR_vFOC / CR_UART | Motor control OPEN / FOC / UART | Editable; OPEN also requires valid calibrated feedback in MOTOR |
| Current menu index × 200; half current × 100 | Phase current / trip / PWM cap / gain | Ma selector directly in Motor setup uses nominal factory command numbers; actual amperes unverified; existing current/trip restrictions retained |
| Protection on/off | Protection policy and thresholds | Editable; critical current/encoder/timing interlocks always enforced |
| Acceleration index | Motion speed, accel, decel, jerk | Editable, different units/model |
| PID Q9 gains | PID Q12 gains | Editable; no assumption of identical physical response |
| Torque/PWM limit | Drive PWM compare limit | Editable with custom safe bounds |
| Position error limit | Protection following/stall thresholds, PID output | Functional alternative, not identical to stock error clamp |
| Encoder calibration | Calibration sweep / same-board backup import | Editable/programming path; actual motor sweep unverified |
| Set origin | Confirm reference / set current position zero | Explicit coordinate reference; not persistent factory origin |
| Origin mode/speed/direction, auto return | UART motion and travel limits | No automatic factory origin return; not implemented |
| UART address/baud | Fixed framed 115200 UART | Not editable; custom protocol has no legacy address |
| Display auto sleep (`autosdd`) | None | Not implemented |
| Factory interpolation | Motion profiles for UART | No switchable factory STEP/DIR interpolation |
| Saved UART motion at boot | None | Deliberately not implemented; no unexpected motion on startup |

Stock values and behavior differ from custom engineering-unit settings. Do not expose cosmetic controls claiming to configure functions absent from the device. Remaining factory features require flash-space optimization, protocol and settings-format design, and validation before implementation. MOTOR has very little available flash and adding these now would risk the commissioning candidate.

## Functional paths inspected

- Reset/startup and settings: `board.c`, `settings_flash.c`, `hc32_settings_flash.c`, `settings_session.c`. Fixed custom journal addresses retained; flash store/poll stubs linked to initialized SRAM. SAVE_SETTINGS rejects if not quiesced; failure stage and register data available. Physical opcode-27 root cause not established.
- Acquisition/interrupt ownership: `feedback_dma.c`, `bringup_main.c`, `run.c`. Source/channel ordering, 20 kHz nominal active timer cadence and 1 kHz idle sampling reviewed. Idle sampling verified previously; active timing and analog behavior unverified.
- Current/phase: `current.c`, `phase.c`, `drive.c`, `output_gate.c`. Factory feedback signs, Q14 rotation, gain rounding, scale floor and PWM compare ordering retained. Default calibration gain 286; raw current cap differs from factory 3000 request intentionally. No changes to protection limits.
- Fault handling: recorded ADC slot2 2758 with offset 2072 deviates 686, exceeding 600 trip. Reproduced in test. Analog cause unknown. Latest firmware distinguishes gate-off, priming and gate-enabled check failures. Recovered timing fault could previously deadlock initial commissioning with invalid LUT; explicit healthy idle acknowledgement now clears only recovered electrical/timing bits and preserves missing-calibration/position interlocks.
- Calibration: factory phase sweep starts without LUT. Custom sweep uses RAM geometry/current/offsets, raw encoder and hardware readiness, no saved settings prerequisite. Host checks 401 ordered samples, direction, closure, forward/reverse agreement and monotonic LUT. Journal commits before modifying LUT; full CRC/structure check before marking verified. Test suite covers blank settings, sweep, journal, reboot, simulated holding and STEP input. Tests are register/feedback models, not proof of physical torque.
- Studio: no writes on connection; setup inhibit, explicit Arm, exact readback for RAM and save; clearly distinguish last readback, draft and persistent save. Profiles and previous settings can fill editors without writes. Reconnect clears old calibration and comparison baselines.

## Release boundary

Keep same-board full backup private. Current-layout MOTOR application updates do not require restoring stock. Factory-core uses another layout and is not the candidate for this test. Hardware validation remains essential. No safe claim of flawless motor operation can be made from CI alone.
