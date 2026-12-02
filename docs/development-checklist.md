# Development checklist

Verified baseline: de6c4f01c6f75c714ac6858305d96c7ec8d28fca; publication 75462754e1b578d464a55199b17939f8edd77dde. All four CI jobs passed; application and HEX hashes identical to prior verified firmware.

## 1. Firmware
- [x] Factory source and compiled control parity; native calibration and enable paths.
- [x] Native settings, transport, mode and persistent write/readback checks in all three modes.
- [x] Static resource audit (196 bytes free flash, 2880 bytes reserved stack). No speculative code size reduction.
- [x] Factory menu coverage disposition: see docs/factory-settings-coverage.md.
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
- [ ] Factory-only settings readback UI (new, CI pending).
- [ ] Actual Windows 7 usability and measured serial/lease timing (bench).

## 5. Diagnostics and recovery
- [x] Live graphs, reports, whitelisted console, calibration data, matched recovery images and full flash verification.
- [ ] Unified firmware-update workflow (new, CI pending).
- [ ] Direct ISP automation: vendor GUI supported; no verified UART CLI/protocol identified. Do not guess destructive commands. Requires actual programmer qualification.
- [ ] Real programmer backup, update and readback (bench).

New work is PC-side only. Keep factory motor-control behavior intact. No additional feature scope before bench results.
