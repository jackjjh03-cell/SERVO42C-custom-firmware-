# Development checklist

Use [the current build manifest](../../firmware/BUILD.json) for the published integration revision, checksums and memory usage. Download the matching package from the [successful verification workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml).

## 1. Firmware
- [x] Factory source and compiled control parity; native calibration and enable paths.
- [x] Native settings, transport, mode and persistent write/readback checks in all three modes.
- [x] Static resource audit; application flash and stack limits are enforced by the build. Refer to the manifest for the current figures.
- [x] Factory menu coverage disposition: see development/notes/factory-settings-coverage.md.
- [ ] Physical stack high-water, IRQ timing and fault recovery (bench).

## 2. Motion control
- [x] Finite position/jog, independent ramps, graphical design conversion and applied native settings.
- [x] Exact C/Python tick parity, physical scaling and absolute position quantization.
- [ ] Measure auxiliary timing and physical motor response (bench).

## 3. PID and torque
- [x] Bounded temporary PID trials, combined candidates, repeated baseline/winner, rollback and context checks.
- [x] Bounded experimental raw torque command with existing native feedback and shutdown.
- [ ] Measured response tuning refinement and physical current/torque conversion (bench).

## 4. Studio
- [x] Named PC profiles, per-mode editor, shared settings and fresh readback.
- [x] Serial cancellation, finite/continuous fault inhibit, link recovery and edit retention.
- [x] Linux and Windows Python 3.8 unit suites and native GUI regressions.
- [x] Factory-only settings readback UI; integrated Studio CI passed.
- [x] Stationary Hold on confirmed disconnect, shared position zero, and faster telemetry polling.
- [ ] Actual Windows 7 usability and measured serial/lease timing (bench).

## 5. Diagnostics and recovery
- [x] Live graphs, reports, whitelisted console, same-assembly calibration archives and verified staged restoration, and full flash verification.
- [x] Unified firmware-update workflow using the external vendor ISP GUI, backup validation and readback verification; integrated CI passed.
- Deferred: direct ISP automation requires a verified vendor programming interface and actual programmer qualification. The current workflow supports the established external programmer without issuing erase or program commands.
- [ ] Real programmer backup, update and readback (bench).

The five software sections are implemented to the current commissioning scope and verified by CI. Remaining open checkboxes are bench-dependent. Proceed using the ordered [candidate qualification procedure](../../docs/factory-candidate-validation.md). Physical torque in N·m, tuning improvements based on measured response, and direct ISP automation are not claimed complete. No additional features or speculative firmware changes before the bench baseline.
