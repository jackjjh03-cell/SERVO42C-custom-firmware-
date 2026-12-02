# Development checklist

Single published firmware and matching Studio. Factory reconstruction is solely a regression reference. Travel limits are excluded. Defer further current/torque calibration work until physical measurements.

## Studio (PC-only)

- [x] Named per-mode and motion profiles, protected local persistence
- [x] Native finite-motion graph, applied jog, independent ramp controls
- [x] PID trial comparisons and configuration-bound recommendations
- [x] Confirmed timing physical-unit native graph (software verified; hardware pending)
- [x] Offline recovery preparation and post-program readback comparison (software verified; hardware pending)
- [ ] Audit all settings, unsaved editor transitions, and fresh readback
- [ ] Further automatic PID search improvements after measured response
- [ ] Direct physical-unit ramp design conversion, quantization/error display
- [ ] Communication throughput and cancellation stress tests
- [ ] Actual Windows 7 usability and compatibility
- [ ] Programmer integration after identifying supported HC32 ISP tooling

## Firmware integration

- [x] Factory control parity and native calibration path
- [x] Single primary finite-motion scheduler with independent ramps
- [x] Guarded UART baud/address setters and handoff (software verified; hardware pending)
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

Studio editor conflict handling: preserve unsaved System drafts across link recovery, distinguish applied controller settings from saved named profiles, and confirm discard on disconnect (software verified; hardware pending).

Resource audit: publish linked flash/RAM reservations and enforce the minimum 2 KiB stack reservation. Actual stack high-water and interrupt timing remain hardware-dependent. Add every-tick PC-versus-C parity for the primary independent ramp scheduler (regression pending).

Physical-unit design conversion: supported native ramp search, quantized command preview and separate Apply implemented (regression pending). Native pulse acceleration is discrete; the displayed weighted-envelope slope is not measured shaft acceleration.

Build-report correction: validate the actual primary linker layout (workspace, C globals, stack, dedicated upper sine RAM). The original reporting assertion failed after compiled firmware verification and factory parity passed; no firmware layout change was made. Extension telemetry now checks cancellation between serial transactions so an operator Disable need not wait for the full extension read (regression pending).

PID search: combine independently beneficial gain terms, measure the combined candidate, repeat the best and restore original gains after each trial. Abort if the underlying native configuration changes. Continuous and finite owned-motion communication failures request one verified inhibit; repeated unknown-state polling does not keep resending it. Motion preset saving validates the on-disk snapshot (regression pending).

Reduced mode profile verification to only the active mode and its six settings, with a second mode read and cancellation between transactions. PID context and response reads check cancellation at each serial boundary. No factory code or setting encoding changed. Regression pending.

Motion admission checks cancel between serial requests before transmitting a profile/lease/move. Optional readback failures during a known active owned finite move request inhibit, just like leased motion. Automatic inhibit is one attempt per active episode; independent cutoff remains required when unconfirmed. Regression pending.

Absolute positioning now calculates the nearest representable pulse count using the factory integer scale, fresh encoder readback and wrap-safe local coordinates. It rechecks geometry at dispatch and sends no movement when the target is within pulse resolution. Relative factory command encoding is unchanged (regression pending).

System and mode profile applies check the complete relevant settings group before each persistent write, reject concurrent controller-side changes instead of overwriting them, and report verified system writes after a partial failure. No firmware command or callback changed. Regression pending.

PID runner offline regression: all 14 prior tests passed against locally reconstructed files whose Git blob hashes matched commit 455130297282380e35ba33615fd4ec1c4344bac9. Further checks now compare active temporary gains and unchanged configuration before enable, before the forward and reverse movements, and after return. Drift while staging blocks enable; staging observes cancellation between gain writes. No firmware changes.

### Local pre-bench regression evidence

Pinned source and test files reconstructed locally and verified by Git blob SHA-1 against cddc6c58db06a6d2dc9c99657bb2443193432b81: both scheduler sanitizer suites passed (7,058 valid cases plus invalid inputs), 186 PC/C per-tick comparisons passed, 17 PID tests and 4 native motion tests passed. The physical-unit conversion now uses factory-scaled distance as well as speed, reports residual distance quantization and rejects unrepresentable distances; 8 timing tests passed locally including 16 nonstandard geometry/microstep/curve conversions. Timing confirmation rejects geometry, session or validity changes during its dialog. This is offline host regression, not a new integrated MCU build or physical qualification. CI is still required for package publication.

Integrated CI for a68e9be: Windows Python 3.8 ran 151 tests (148 pass, 3 platform skips); Linux unit tests, backup tests, both C sanitizer suites and basic GUI smoke passed. Extended GUI smoke failed because transient link loss reset the selected UART motion type, preventing the subsequent Timed Jog layout. Fixed selection retention while motion stays blocked on unverified state, and added explicit assertions after both communication interruptions. Compiled MCU logs confirm factory control comparisons, native calibration, all baud rates/modes, flash guards, torque and finite-motion dispatch; application extent 31,036, flash free 196, stack reservation 2,880 bytes. New integrated verification required before publication.
