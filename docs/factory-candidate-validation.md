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

Use the firmware and Studio from the same bench package or from the [latest successful verification workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml). Record the application SHA-256 and one result per gate (PASS / FAIL / not run), and export the Studio report after a failure. Stop at the first unexplained failure.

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
| 6c | Startup diagnostics and UART recovery | Confirm Studio can read a known startup fault with motion and settings controls locked. With output isolated, interrupt a read request before its checksum, allow an idle gap and confirm the next complete read succeeds. Record the baud and gap used. |
| 6c.1 | First setup with erased settings | On a spare controller with a verified backup and absent calibration, confirm the OLED asks for Enter and Studio reports first setup. Observe PWM independently. A held key at reset, an idle key and a held press must all leave outputs inactive. A deliberate press and release starts the original phase test. Verify subsequent boots with usable settings skip the prompt. |
| 6d | Independent motors and following | Connect two unloaded motors using separate adapters, then repeat with a qualified shared adapter. Verify motion and Disable affect only the selected address. Start following and move the leader slowly in both directions. Confirm normal Stop retains follower hold, and loss of leader readback ends following and requires explicit restart. |
| 6e | Settings recovery image | Use a complete same-board backup and current flash read to create the settings-only file. Verify post-programming flash with `--verify-after` before applying motor power. The model suite exercises cuts during rollover without writing to a physical controller. |
| 7 | Tuning and response | After motion is stable, collect unloaded response CSV and run bounded PID trials; original gains restored; no recommendation automatically saved |
| 8 | Instrumentation | Compare scope measurements and observed timer cadence with native telemetry; current and torque conversion remain raw until independently calibrated |
| 8a | Stack high-water | Record the linked stack bounds and measure the peak on hardware through startup, calibration, settings commits and overlapping motion, current and UART interrupts. Record the workload and measured reserve. |
| 9 | Windows 7 | On Windows 7 with Python 3.8 and the intended USB-to-UART driver, run the bundled launchers. Verify a read-only connection, live graphs, Diagnostics copy, disconnect and reconnect after unplugging and reconnecting the adapter. Record the adapter model, driver version and measured communication timing. |

### Stack measurement

If the board supports SWD debugging, halt at reset before the first instruction executes. Use the matching linker map to verify the MSP equals `__stack_top`. Fill the interval from `__stack_floor` up to, but excluding, `__stack_top` with a known canary pattern. Confirm the filled addresses by readback, then run the bench workload. After the controller is stationary and its drive is independently secured, halt without resetting and read the same SRAM interval. Record the lowest changed address and the reserve between that address and `__stack_floor`. A canary scan measures overwritten bytes. Stack space reserved but skipped by writes can escape it, so record the compiler estimate as well.

### Shared UART adapter

Keep the controllers on dedicated adapters while updating them. Install the same BUS1-capable application on every controller sharing the bus. Read the address of each controller individually before joining the bus. Studio checks the selected address's firmware on each connection and reconnect. This check cannot count boards with the same address or identify unselected controllers.

Shared adapter mode uses two data paths at compatible logic levels. The adapter TX drives the controllers' RX inputs. The controllers reply on a return path that reaches only the adapter RX. Use a common signal reference. A compiled two-controller test showed that routing a native encoder reply into a peer's RX can make the peer interpret it as a new request. A single-wire connection that feeds replies to every controller is unsuitable.

The compiled UART register checks verify that the addressed board enables PA14 for a reply and configures it as a GPIO input afterward. Actual connector idle levels, rise times and powered-off behavior depend on the board and adapter wiring. With motor outputs isolated, verify the two data paths on a logic analyzer or scope. Check that the return idles high, that idle or unpowered boards neither clamp the line nor get back-powered through it, and that a reply reaches only the host. Use a return combiner or powered-off protection if the direct connection fails those checks. Configure and read back unique addresses one board at a time before putting them on the shared adapter.

Start bench testing at 115200 baud. With motor outputs isolated, connect both addresses in Studio and turn one shaft by hand. Confirm only its encoder readback changes. With secured, unloaded motors, move and stop each one individually before selecting a leader. Measure Stop, Disable and lease-renewal latency during polling and following, including when a different address loses power, a reply goes missing or the adapter is unplugged. Confirm a reconnect does not resume following or replay a move. Physical shared wiring and motion timing are pending bench verification.

The initial session need not perform every measurement. In particular do not deliberately overload the motor or energize an unverified power stage. Collect the report and the first failed gate rather than changing several controller settings at once.
