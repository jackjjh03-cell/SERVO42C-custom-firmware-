# Development checklist

Single published firmware and matching Studio. Factory reconstruction is solely a regression reference. Travel limits are excluded. Defer further current/torque calibration work until physical measurements.

## Studio (PC-only)

- [x] Named per-mode and motion profiles, protected local persistence
- [x] Native finite-motion graph, applied jog, independent ramp controls
- [x] PID trial comparisons and configuration-bound recommendations
- [x] Confirmed timing physical-unit native graph (regression pending)
- [x] Offline recovery preparation and post-program readback comparison (regression pending)
- [ ] Audit all settings, unsaved editor transitions, and fresh readback
- [ ] Further automatic PID search improvements after measured response
- [ ] Direct physical-unit ramp design conversion, quantization/error display
- [ ] Communication throughput and cancellation stress tests
- [ ] Actual Windows 7 usability and compatibility
- [ ] Programmer integration after identifying supported HC32 ISP tooling

## Firmware integration

- [x] Factory control parity and native calibration path
- [x] Single primary finite-motion scheduler with independent ramps
- [x] Guarded UART baud/address setters and handoff (regression pending)
- [ ] Audit remaining factory menu settings and supported command values
- [ ] Measure stack and interrupt budget; optimize only with equivalent behavior
- [ ] Review fault detection and bounded recovery after functional baseline

## Hardware-dependent validation

- [ ] OPEN/FOC STEP/DIR and UART; EN low/high/Hold
- [ ] Calibration, release/hold, finite jog, absolute/relative positioning
- [ ] Auxiliary timer cadence, commanded versus measured motor response
- [ ] Automatic tuning repeatability under real loads
- [ ] Electrical current scaling and closed-loop current/torque control
- [ ] Fault and communication recovery, independent stop, adapter handoff
- [ ] Real programmer backup, update and readback

A checked implementation item does not imply physical qualification. CI must pass before publishing a matched package. Keep working control paths unchanged unless a concrete defect is reproduced and tested.

Studio editor conflict handling: preserve unsaved System drafts across link recovery, distinguish applied controller settings from saved named profiles, and confirm discard on disconnect (regression pending).
