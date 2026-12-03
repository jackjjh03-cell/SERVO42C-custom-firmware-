# Factory candidate qualification

This sequence is for the current OpenSERVO42C application and its matching Studio package. Automated model tests are not physical qualification.

## Before applying motor power

- Use an unloaded, securely mounted motor with independent power removal and a suitable current-limited supply. Do not install on a working mechanism.
- Verify a complete original backup from the **same controller**, including settings, identity, calibration knots and LUT. Restore and confirm stock operation first if the independent custom layout was previously used.
- Use the candidate application HEX only; do not mass erase or program another board's identity/calibration. Verify the HEX hash and application limit in BUILD.json.
- Retain the same motor, magnet, supply and stock settings for comparison. Stock startup may energize or move the motor depending on saved settings.
- Record the actual build commit, controller revision and motor wiring.

## Ordered bench sequence

1. **Stock baseline:** confirm local calibration and normal FOC holding, record scope readings and settings as needed. If stock does not work, stop; this does not establish a valid candidate comparison.
2. **Factory candidate boot:** confirm original-style display/menu, no unexplained startup fault, normal UART diagnostics, valid calibrated encoder reference. Do not bypass reported magnet or current-offset faults.
3. **Studio connection:** open the primary Connect controller workspace; verify automatic readback and no commands enabling motion on connection. Disable output and verify the controller reports disabled and shaft torque releases.
4. **Holding and factory modes:** with appropriate current setting and independent cutoff, confirm local calibration, FOC holding, disable/enable and external Step/Dir. Test OPEN only in its intended operating mode, not as an encoder fault bypass.
5. **UART finite motion:** select UART while inhibited, explicitly enable, then command a small 10-degree move at native speed 1. Compare commanded versus actual direction and angle. Repeat reverse, then compare constant, trapezoid and S-shaped profiles. Do not increase speed or load until this works.
6. **Fault behavior:** do not deliberately jam or overload the motor to induce a stall. If an ordinary fault occurs, record the native fault and Studio status. Use independent cutoff for unexpected operation. Acknowledge the native stall only after correcting its cause, with output inhibited; confirm no automatic re-enable.
7. **Settings and tuning:** verify readback after one deliberate persistent settings change and power cycle. After ordinary motion is demonstrated, run the bounded PID trials with an unloaded motor. Confirm temporary gain rollback, explicit recommendation review, and no automatic save.
8. **Evidence:** save diagnostics and CSV, note which stage passed or failed. Capture relevant current/PWM/encoder waveforms only using appropriately rated, isolated/differential measurement methods; do not attach an earth-referenced probe to a floating switching node.

Stop at the first unexplained fault or behavior that differs materially from stock. Do not proceed to the next step on the assumption that firmware will recover. The PC inhibit and serial Disable are software controls, not an independent emergency stop. A successful test of one motor and one board does not qualify other hardware.

## Model qualification

The primary build checks application size below 0x7A00, reserved-region exclusion, original reference assembly hash, the compiled UART/mode/motion/rollback/acknowledgement tests, and differential current/position interrupt state. Timing measurements on real hardware, analog behavior, physical motor response, and calibration persistence remain separate acceptance criteria.

## Bench acceptance record

Use the matching package from the [latest successful verification workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml). Record one result per gate (PASS / FAIL / not run), and export the Studio report after a failure. Do not continue after an unexplained failure. A failure does not imply that the next gate is defective.

| Gate | Test | Acceptance criterion |
|---|---|---|
| 1 | Stock controller and same-board backup | Stock calibration, holding and ordinary motion work; two independent full flash reads match |
| 2 | Candidate application update | Compare two independent original reads; external programmer writes application only; separate full readback matches application and every reserved byte before boot |
| 3 | Initial boot and connection | Original menu works; no unexplained fault; Studio reads the selected COM port, baud, address and mode without issuing enable or motion |
| 4 | Calibration and native modes | Local calibration completes; encoder and LUT status valid; EN L/H/Hold and OPEN/FOC STEP/DIR behavior agree with stock; explicit release and hold work |
| 5 | UART motion and profiles | 10-degree forward/reverse moves at native rate 1; repeat finite moves and local zero/absolute positioning; planner Apply sends no motion; independently verify angle and direction |
| 5a | Shared encoder reference | With motor inhibited, rotate the shaft manually and confirm live encoder direction/position. Set zero in Studio, confirm OLED zero, then set zero onboard and confirm Studio follows. Verify small motion relative to the shared reference. |
| 5b | Stationary UART Hold | Set EN to Hold, enable with protection active, stop motion, disconnect Studio and confirm shaft still holds. Reconnect read-only; close Studio again and confirm hold. Separately switch UART off onboard while stationary; confirm hold remains and reselect the same baud to reconnect. Explicit Disable must release torque. |
| 6 | Settings and communication | Change and read back an appropriate setting while inhibited; verify profile save/apply and mode switching, persistence after reboot, and endpoint handoff; verify loss/reconnect without unintended enable |
| 6a | Saved calibration restore | After a successful native calibration, save a same-assembly archive and independent full backup. With output inhibited, restore the archive; verify all 200 committed knots, LUT validity and no unexpected movement. Reboot with motor power controlled and confirm calibration is retained. Do not deliberately interrupt flash programming. |
| 6b | Telemetry cadence | At the normal baud, compare displayed acquisition cadence while stationary and during a small unloaded move. Verify stable replies, no unexpected lease expiry and responsive Disable. Record the measured cadence rather than assuming a target rate. With matching firmware, confirm the Dashboard shows Fast telemetry; record monitor Hz and read duration, and save a diagnostic report with the transaction count. Test both stationary hold and commanded movement. Compare against the same adapter and baud rate on the earlier scalar interface if needed. |
| 7 | Tuning and response | After motion is stable, collect unloaded response CSV and run bounded PID trials; original gains restored; no recommendation automatically saved |
| 8 | Instrumentation | Compare scope measurements and observed timer cadence with native telemetry; current and torque conversion remain raw until independently calibrated |

The initial session need not perform every measurement. In particular do not deliberately overload the motor or energize an unverified power stage. Collect the report and the first failed gate rather than changing several controller settings at once.
