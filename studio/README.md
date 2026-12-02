# OpenSERVO42C Studio

Studio is the PC application for setting up and controlling the SERVO42C. It also provides live feedback, tuning tools, calibration and diagnostics over UART.

## Installation

Download and extract a [matching firmware and Studio package](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml).

On Windows, install Python with Tk support, run `setup_studio.cmd` once and launch `Start Studio.vbs`. If it fails to open, try `start_studio.cmd` to see the startup output. Python 3.8 is the intended version for Windows 7.

On Linux or from a terminal in the project directory:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

## Connecting

Select the COM port for your UART adapter and click **Connect controller**. The default is 115200 baud, address E0. Set baud and address directly in the connection bar to match the controller's OLED menu.

Studio can read the controller in OPEN, FOC or UART mode. Connecting does not change settings or enable the motor. If a control status cannot be read reliably, the affected controls stay disabled.

## Dashboard

Select the controller mode from the dashboard or the System settings tab. Disable the motor before applying the change.

OPEN and FOC are for external STEP/DIR control. In UART mode, select how you want the direction buttons to work:

| Movement | Function |
|---|---|
| Position | Move by a selected number of full steps, or hold the button to move continuously |
| Velocity | Continuous movement until stopped or the command lease expires |
| Jog | Move at a set speed for a set duration |
| Torque (raw) | Time-limited experimental raw torque command |

With output disabled, use **Set local zero** before entering an absolute target. Position units and travel per revolution are shared between the move input and the graphs. Finite moves are limited to one revolution per command. Select speed, motion profile and ramp on the Dashboard, alongside the Position controls. Speed is currently entered in pulses per native tick and timed jog duration in native ticks. Releasing a held direction button disables output.

The Dashboard and Live graphs page share the same history and controls. Graphs show position, following error, estimated speed in RPM, raw drive demand, both raw ADC feedback channels and electrical phase. Position follows the chosen display units, and an accepted absolute move shows its requested target. OPEN still shows available raw feedback without inventing encoder position or load. Freeze, clear, select a time window or export the native samples to CSV. Hover over a graph to inspect recorded values. The expanded graph page shows min/max, mean and peak-to-peak statistics for the window and offers automatic or zero-inclusive Y scaling. Display units, travel per revolution, graph preferences, window size, movement increment and finite profile shape are remembered. Motion speed, duration and torque demand start at conservative defaults; no motion resumes automatically. Check travel per revolution if changing the mechanical setup.

## Motor setup

There are four tabs: **System**, **OPEN**, **FOC** and **UART**.

System contains the shared settings, including microsteps, direction, enable input mode, protection and interpolation. Protection must be enabled for Studio-controlled motion. An existing factory-disabled setting can remain unchanged when applying other system settings; Studio will not switch protection off. The other tabs have separate profiles for motor current, Kp, Ki, Kd, current-loop gain and PWM limit.

To keep your FOC settings while experimenting with UART:

1. Select FOC and use **Read active values** in the FOC tab.
2. Click **Save profile**.
3. Switch to UART through Studio.
4. Edit the UART profile, then use **Apply to controller** with the motor disabled.

**Undo** and **Redo** sit above the settings tabs. **Restore defaults** sits below them and names the selected tab. All three act only on the current editor. Undo restores the last read or saved values (or the values before restoring defaults), and Redo restores the undone edits. Each tab has its own single-step history. Restoring mode defaults fills the original factory current and gain values. System defaults restore the editable shared settings while keeping protection unchanged. None of these actions resets the controller, changes its operating mode, or writes to flash. Apply or save explicitly when ready.

Each mode has a named PC profile library. Create a new profile from factory defaults with New, or use Save as to duplicate the current editor. Select, rename, delete, import or export profiles on the respective mode page. Selecting or saving a named profile never changes the controller. Apply to controller writes and verifies the current editor, and records the last successfully applied values for future explicit mode switches. The controller itself still has one shared settings record. A mode switch restores last applied/captured values, not an unapplied dropdown selection. Changing modes on the OLED alone does not restore these profiles. Check the profile before applying it to another motor.

OPEN Ma is selected in 200-unit increments (stored as native indices 0–12). The pinned factory command accepts 0–2400; nonzero values receive a native +600 raw offset in OPEN mode. The controller is advertised as 3 A hardware. FOC and UART regulate current automatically with their original position/current loops; OPEN Ma is not a current cap in those modes. Do not equate raw demand or ADC counts with measured amperes. Position gains use the factory Q9 format; the other gain and PWM values are raw units. Settings show the editor, controller readback and saved profile side by side. Changed values are highlighted and edited tabs are marked with an asterisk. Hover over or focus a field for its purpose and range. Use Import profile or Export profile below the selected mode to transfer an individual profile; import only edits the selected tab.

## Motion planner

Open Motion planner directly next to UART movement on the Dashboard; the UART settings shortcut opens the same inline panel. Apply closes the panel and selects Jog when the verified operating mode is UART. No extra settings page is required. The Native preview uses the connected controller's geometry and microsteps, the real finite pulse scheduler, the selected pulse rate and acceleration/deceleration ramps. The velocity/position/acceleration plots show commanded pulse progression in native ticks; they are not a motor-response measurement. Apply to motion / jog copies the validated curve, rate and ramp into Dashboard controls and selects Planned distance in the UART Jog settings. It also copies the preview travel magnitude into the jog distance field. Forward and Reverse choose direction explicitly; the preview direction does not override them. Each click requests one native finite move. Position moves share rate/curve/ramp, not the jog distance. Planned distance is the default Jog type, with a conservative 10-degree initial distance and native rate 1. Choose Timed lease in Jog for the original bounded velocity behavior (no shaped ramp). Continuous velocity, hold-to-run and raw torque are not finite moves and do not use the finite trajectory. Applying a preview sends no commands, enables nothing and never switches the controller mode; the existing finite dispatcher verifies readiness and configures the curve before transmitting. OPEN and FOC retain the original external STEP/DIR path, so the planner cannot drive them directly. A future external pulse generator could use a planner designed for that interface. The separate Design preview uses revolutions, RPM and independent peak acceleration/deceleration limits. Select Trapezoid for linear velocity ramps or S-curve for smooth cubic velocity ramps with zero acceleration at the endpoints. Short moves automatically reduce peak speed to fit the travel. The duration includes acceleration, cruise and deceleration. The design preview remains offline; the native preview is executable with compatible firmware. Select Forward or Reverse to preview signed travel. Sliders provide quick adjustment; editable numeric fields allow exact values within their displayed control ranges. Invalid entries prevent copying or exporting a stale preview. Export preview CSV saves commanded data only: full per-tick signed pulses for native moves, or sampled position, velocity and acceleration in physical units for design moves. The preview direction does not override the direction button. Native independent ramps require ASY1 support.

## Calibration

Use the onboard Calibrate menu for initial calibration if UART is not yet available. Once connected, Studio can request the factory calibration sweep, display its progress and read back the saved calibration knots.

Calibration moves the motor even though normal motor output is inhibited. Uncouple the shaft and have a separate means of cutting motor power.

## PID tuning

Studio runs short forward and reverse trials in UART mode and suggests gains based on the measured response. Recommendations can be copied into the UART profile for review before saving. Trial gains are not saved automatically.

## Diagnostics

The Diagnostics page shows native controller readings and serial traffic. You can copy or save a report, inspect individual read-only commands in the serial console and export available samples to CSV.

If Studio cannot connect, check that the controller has finished starting up and calibrating, verify the UART wiring and signal levels, and confirm the baud rate and address. Connection errors provide specific checks for the port, wiring, baud, address and packet integrity. The workspace indicates moving, enabled, inhibited, waiting for EN, calibration or unknown control state. An activity indicator shows which operation is running, including changed settings, PID trial count and calibration-table reads. Calibration retains its native sweep progress. Copy the diagnostic report if the problem continues.

The offline recovery tool can combine a verified application with two matching full backups from the same board, preserving the original reserved flash region. It does not flash the controller.

Use a hardware power cutoff during testing; the serial Stop/Disable button is not an emergency stop.

[Project home](../README.md) | [Firmware](../firmware/README.md)

### Motor hold and release

Connect is read-only. If Studio is monitoring a standalone controller, Take control / release asks before stopping it and acquiring ownership. With verified output inhibited, Hold motor explicitly enables UART holding through the existing native enable interlock; it sends no movement command. The same button becomes Release motor once inhibit is released. Release and STOP both use the verified native disable path, including PWM gate confirmation. Normal finite-position or planned-distance jog completion leaves the native holding path in charge, so a subsequent jog need not re-enable. A timed lease, continuous-motion lease expiry or hold-to-run button release deliberately inhibits output; do not automatically re-enable after an expired lease, fault, reconnect or mode change. Actual energized state is determined from native feedback, not a toggle preference. Support any load before releasing the motor.

Motion inputs are checked locally as well as by the serial client and controller. Invalid jog distance (including travel that rounds to zero pulses), speed, curve, ramp, timed lease or raw torque demand disables the direction buttons while the field is corrected. Protocol-valid values are not a guarantee of safe motor or load operation; determine practical limits on the bench.

Named motion presets are available inside the native planner. Defaults creates a conservative draft, Save as stores distance/rate/curve/ramp in a local JSON library, and selecting a preset loads it for preview. Delete removes only the selected PC entry. Apply is a separate action and still validates the connected geometry and native capabilities. No preset changes controller mode, energizes the motor, stores onboard profiles or starts a movement. Independent RPM design previews are not executable presets.

The native motion planner also displays an approximate observed tick frequency after a stable operator-started UART Velocity segment. Studio uses the midpoint of existing pulse-position reads, with at least three consistent intervals spanning one second. It starts no test motion and sends no extra UART queries; estimates are session-local and never used for motion admission. When available, it reports the approximate command duration and peak RPM of a native plan; these are not calibrated shaft measurements. Use a low-rate unloaded run with independent cutoff during commissioning, and compare measured shaft speed or independent timing before relying on physical units.

The native planner includes a bench-confirmed RPM converter. Independently measure and enter the actual auxiliary tick frequency; an observed host estimate is not silently accepted. If a passive estimate exists and differs by more than 10%, investigate before converting. Requests are bounded by the native 1–127 pulse rate and the advertised 1000 RPM range, rounded down to a representable rate, and shown as a draft only. Apply still follows the original native path and no RPM conversion starts motion. Timing confirmation is session-only and cleared on new connection, mode/geometry changes, calibration or lost link. The native rate and preset format remain unchanged.

Automatic PID tuning compares up to seven small one-axis native Q9 changes (a zero gain remains disabled). The baseline and any promising improvement are repeated, with at most nine forward/reverse pairs (18 short moves). The score uses the worse directional response and rejects nonrepeatable improvement; a drifted starting position or failed/cancelled move aborts the whole sequence, with the original RAM-only trial rollback. The recommendation defaults to existing gains unless the improvement repeats. The report lists each gain set and score. Use only with an unloaded, secured motor, appropriate supply/current limit and independent cutoff after basic motion is verified. No closed-loop current conversion, stability guarantee or automatic persistent write is introduced.

The native motion planner can preview independent acceleration/deceleration exponents, save them in PC presets, and copy them into finite jog only on controllers advertising the independently verified ASY1 capability. Older firmware retains linked ramps (Decel = Same). An unequal-ramp draft remains preview-only on older firmware; the client rechecks capability before every extended configuration write and confirms readback before finite movement. The primary development build now integrates the qualified ASY1 scheduler; firmware and Studio are distributed together only after the normal regression gates pass. Native RPM/seconds remain dependent on measured timing.

The Phase feedback page includes an explicit read-only electrical reference capture on CUR1-capable firmware. It reports the two factory startup ADC zero offsets, raw channel samples, supply-scale ADC and signed offset-minus-sample counts. Invalid startup offsets or samples suppress derived differences. The last capture is included in the diagnostic report, labeled potentially stale; older firmware reports unavailable. No automatic motor commands, gain writes or additional background polling are used. These sequential host reads are not synchronous or calibrated winding-current measurements, especially with PWM disabled. Independent current measurement and sensor scaling are required before displaying amperes or N·m. Passive timing now timestamps optional pulse-position reads at their query midpoint.

The Phase feedback page has a PC-only current calibration worksheet. Enter at least five independently time-aligned signed current/ADC difference pairs per channel, spanning both polarities and near zero. The fit reports mA/count, intercept, residuals and measured interval; invalid/nonlinear data is rejected and the estimate function refuses extrapolation. Export CSV preserves input measurements and residuals. It deliberately does not apply a current limit, calibrate torque, start motion, or treat sequential UART samples as simultaneous scope measurements. Measurements must be acquired safely using appropriate independent winding-current instrumentation, not supply current.

When the motor is released and held again, the native controller samples the current shaft angle to establish a fresh internal hold target. Studio retains its local zero based on the separate multi-turn encoder readback, clears any previous requested target, and does not compute speed across enable/disable transitions. If encoder/calibration validity is lost, set local zero again before absolute movement. Keep the shaft stationary while energizing; verify physical holding behavior during initial bench testing.

The owned UART constant-rate path now budgets emitted pulses independently of motion IRQ position consumption, matching the planner's exact count even if consumption is delayed. Shaped moves finish their complete scheduled tail before the native completion delay. The command preview excludes additional native completion/settling time. Standalone factory motion remains unchanged. This is a firmware integration change subject to compiled regression and bench verification.

PID trials use the separate native multi-turn encoder readback (0x30), not the local feedback coordinate reset when output is enabled. Trial endpoints use the quantized command pulse count and the factory's integer microstep scale, including non-power-of-two microsteps. A count mismatch or unavailable encoder sample aborts the trial; existing temporary-gain rollback is retained. This is a host-side correction, not a change to the control loop.

Local profile files are protected from silent replacement when unreadable or changed since loading. Restore-profile read failure blocks automatic profile restoration and mode switching; named-library failure disables named-profile editing while keeping the existing file intact. Repair or move the affected local JSON file, then reconnect. No changes are made to the controller merely by loading or saving a PC profile.

The PID tuning page retains host-sampled traces for each forward/reverse trial, compares the selected gain set with the initial baseline in position, following error and raw demand, and exports full trial samples. It checks the tested native configuration against a fresh full read before copying recommended gains into the UART draft. Mode, calibration, settings changes, faults or uncertain connection invalidate recommendations while preserving historical plots. Draft replacement requires confirmation for unsaved edits. No gains are automatically written or persisted.

The System tab provides guarded controller UART baud/address changes on UAR1-capable firmware. Release output and change one value at a time. Studio sends the factory 0x8A/0x8B menu command once, then verifies the new connection and inhibited output using read-only commands; if the original setting remains, it reports failure without retransmission. The connection bar and reconnect endpoint follow the reconciled host setting. If neither endpoint responds, check the controller OLED and reconnect manually. Adapter support for nonstandard 25000 baud varies. Older firmware retains OLED-only transport configuration.

With independently confirmed native timer frequency, the planner can display its native commanded profile in seconds, RPM and RPM/s. The graph uses the existing quantized pulse schedule; these are nominal command units, not measured shaft response. A fault, uncertain readback, geometry change or contradictory observed timing clears the conversion. Native tick CSV remains the exact command evidence.

The offline Verify flash readback tool compares a complete external post-programming read (before running the firmware) against the matched application HEX and two matching same-board pre-flash backups. It reports separate application and reserved-region byte mismatch counts without exposing board-specific bytes. It does not operate an external programmer or claim verified motor operation.

Unsaved System edits survive loss and recovery of a serial link. A fresh controller readback is shown separately; Apply is blocked until explicitly reloading and reviewing the conflict. Named-profile edits remain marked when they have been applied to the controller but not saved to the named PC profile. Disconnect/exit confirms before discarding unsaved settings. Reconnect retains editor drafts; Stop/Disable never requires saving or discarding edits.

Design preview can now convert to a native draft using confirmed timer timing and live geometry. It searches supported power-of-two ramp exponents for the shortest native schedule satisfying requested RPM and weighted command-envelope acceleration/deceleration ceilings. The conversion shows quantized peak, duration, factory-scaled travel and envelope slopes, then opens the exact native graph. Instantaneous pulse-rate changes and native interpolation can differ; the envelope is not measured acceleration or a hardware safety limit. Review and Apply separately; conversion never sends a motor command.

PID tuning can test one combined candidate made from independently improved terms, with at most ten forward/reverse pairs. Gains remain temporary and rollback is verified; any native configuration change invalidates the trials. On communication loss during a known active Studio-owned finite move, Studio requests a single inhibit, rather than allowing the move to continue simply because it is not leased. If that request cannot be confirmed, use independent hardware cutoff. Motion preset edits also reject malformed or conflicting on-disk files.

Firmware update opens a guided offline workflow: validate two independent full backups, launch the installed HDSC/XHSC ISP GUI, copy the exact matched application path, then verify a separate pre-boot full flash readback. The original private recovery HEX tool remains available. No undocumented CLI switches, automatic erase/program commands or boot actions. System also displays native factory-only and derived settings with their ownership restrictions; these values are not editable generic commands.
