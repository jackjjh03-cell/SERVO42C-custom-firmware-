# MOTOR integration audit 0.1.32

Full-feature MOTOR is the product; the tested factory-core build 5bbc5fc3 is a separate reference. The report that it can calibrate establishes a useful hardware baseline, not proof that MOTOR is electrically qualified.

## Changes

- Both axes now share one factory-derived Q14/Q11 current kernel for all normal modes and the calibration sweep, using the exact recovered sine table, phase prediction, compare polarity and 26-bit PWM duty mask. Existing ADC/encoder/overcurrent/timing checks and PWM limits remain in force.
- Seed previous calibrated angle on arm as factory reset_position_state does. Reject a DMA snapshot whose completion status changed during the read.
- Plan finite UART moves in foreground with current interrupts enabled, then recheck gate, EN, feedback, faults, mode, reference, travel and unchanged starting position before publishing. Both trapezoid and S-curve are retained. Normal position calculation remains serialized with ADC; physical worst-case timing is not established.
- Preserve the full independent MOTOR wire protocol and Studio, all modes, PID, profiles, diagnostics and travel limits. Do not flash factory-core as the primary product.

## Verification and limits

Host CTest: 42/42 passed locally, including the new 4096 phase/axis combinations and first predicted phase at arm. Existing suite also covers 20000 fixed-point current vectors and the recovered 1280-entry sine digest. ARM linked image: 30208/30208 bytes; reserved settings/calibration untouched by application export. No free application flash in this toolchain; the CI link must enforce the same limit. These are algorithm and host-model comparisons, not a physical or cycle-accurate proof. The independent motor startup, ADC rail fault mechanism, flash writes, full-rate interrupt timing and energized PC calibration require physical validation.

Keep a complete same-board backup including the successfully calibrated factory LUT before changing layout. Use the matching full MOTOR-Studio package, not factory-core or BRINGUP. Keep the motor uncoupled, supply current limited, independent cutoff available. Never disable the rail trip to conceal a fault.
