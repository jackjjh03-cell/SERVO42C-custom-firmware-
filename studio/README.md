# OpenSERVO42C Studio

Desktop configuration and diagnostic software for OpenSERVO42C firmware on the MKS SERVO42C.

> [!WARNING]
> The motor firmware is experimental. Use BRINGUP for passive diagnostics; do not perform energized calibration or motion until the electrical feedback issue has been resolved and hardware qualified. Serial disable is not an independent emergency stop.

## Installation

Download and extract the matching source ZIP from the firmware's successful [GitHub Actions build](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/open-firmware.yml).

**Windows:** Install Python with Tcl/Tk. Python 3.8 is the intended Windows 7 baseline; actual Windows 7 behavior has not been verified for every current build. Run `setup_studio.cmd` once, then double-click `Start Studio.vbs`. If startup fails, use `start_studio.cmd` for dependency messages.

**Linux or terminal:** From the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

Studio is supplied as Python source and launch scripts, not a standalone installer.

## Connecting

Use a voltage-compatible UART adapter, confirm the wiring against the board, select the serial port and click **Connect / reconnect**. Studio uses 115200 baud and the custom firmware protocol; stock Makerbase firmware is not supported.

Studio identifies the firmware without sending motion commands. This branch supports firmware versions 0.1.1–0.1.3. BRINGUP opens Advanced → Diagnostics automatically. MOTOR exposes the full interface, subject to the controller state and capability checks.

If a cable is disconnected or communication fails, the controller state becomes unknown and ordinary commands are blocked. Reconnect after independently verifying the motor state. Failed writes are not automatically retried and interrupted operations do not resume automatically.

## Workspace

| Page | Purpose |
| --- | --- |
| Dashboard | Position, target, following error, RPM, load and recent graphs |
| Motion | Closed-loop Step/Dir, open-loop Step/Dir and serial motion modes |
| Motor setup | Protection, PID, motion, drive and travel settings |
| Tuning / PID editor | Gain editor, response preview and tuning tools |
| Tuning / Response trace | Controller-side data recording and CSV export |
| Advanced / Calibration | Readiness checks, encoder sweep and correction table |
| Advanced / Teach travel | Teach physical endpoints with motor output disabled |
| Tuning / Phases | Signed winding-feedback readings |
| Advanced / Diagnostics | Hardware status, calibration inspection and reports |

The connection bar and Disable output command remain accessible. An independent hardware stop is required for motor operation.

## Diagnostics and BRINGUP

When BRINGUP is detected, Studio opens Advanced → Diagnostics and blocks ordinary motor and configuration commands. The hardware snapshot updates approximately once per second.

- **Read hardware and timing snapshot:** inspect the current hardware readings.
- **Inspect calibration:** check the correction table and encoder status.
- **Copy full report:** collect available readings, register data and recent errors. Cached information is labeled when live reads are unavailable. Paste the report into a text file if needed.
- [Scope testing guide](../docs/bringup-scope.md): expected results, measurement points and equipment precautions.

Rotate the shaft by hand to observe the raw encoder angle. Missing calibration is different from a failed raw encoder. The ADC values are raw counts, not amperes or calibrated supply voltage. Read the scope guide before connecting measurement equipment. Exact probe points depend on board revision.

If readings are unexpected, stop any unsafe testing, copy a report and check [GitHub Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues). Include build commit, OS, hardware revision, motor and supply, steps to reproduce, expected versus observed behavior and relevant files. Review for private details; never attach full factory dumps or device identity.

## Motor setup

The following functions describe the development interface, not hardware-qualified operating instructions.

Read the current settings before editing. **Apply to RAM** changes the running configuration; **Save current configuration to controller** saves the active configuration. Saving invalidates the mechanical reference. Unapplied editor values are not saved.

| Group | Settings |
| --- | --- |
| Drive | Motor step angle, microsteps, direction, enable polarity, current and PWM limits |
| Protection | Following-error and stall thresholds, dwell times and policy |
| PID | Kp, Ki, Kd, deadband and output limit |
| Motion | Speed, acceleration, deceleration, jerk and profile |
| Travel | Absolute minimum, maximum and enable |

Drive setup calculates pulses per revolution and steps/mm from motor and transmission settings. Importing a JSON profile fills the editors only. Exported profiles contain active configuration, not calibration tables or the mechanical reference.

## Monitoring and motion

The Dashboard supports position, error, speed and load graphs with selectable time windows, freeze, clear and CSV export. These graphs are host-rate snapshots, not PWM-rate measurements.

Position can be displayed in counts, degrees, revolutions, millimeters or inches. Motion units are selected separately. Linear units require the actual travel per motor revolution, including gearing. Native calibrated resolution is 65,536 counts/revolution.

Closed-loop and open-loop Step/Dir follow external pulses. Serial modes offer position, velocity, jog and torque commands. Select the appropriate mode before arming. MOTOR 0.1.3 can automatically arm relative closed-loop Step/Dir at startup when valid saved settings and calibration are present, external EN permits and feedback is healthy. Do not rely on automatic holding to secure a load.

## Travel limits

After hardware qualification, disable output and external EN, establish a known physical reference, begin teaching, move the mechanism by hand to each endpoint and capture the minimum and maximum. Enter inward margins, apply the limits and save if needed. Reestablish the reference after saving. Software limits cannot replace physical stops.

## PID tuning

The PID editor accepts Q12 gains (4096 = 1.0), deadband and output limit. Its calculated preview is an illustration of PID contributions, not a prediction of motor behavior.

Controller-side traces contain up to 160 samples at a selected interval. Analysis includes following error, overshoot, settling time and demand. PID Trials compares suitable recorded moves; Gain Search proposes gains within reviewed bounds. It is supervised, not unattended automatic tuning. Faulted or incomplete traces are excluded from ranking.

## Encoder calibration

Energized calibration is not recommended in the current development build. The intended procedure uses an unloaded secured motor, readiness checks, a forward and reverse sweep, correction-table generation and explicit verified programming. Preserve the original full flash first. The current setting is in raw ADC counts. Programming invalidates the mechanical reference. Never increase current or bypass faults to force a sweep.

## Files and recovery

Studio saves serial and graph preferences locally. Configuration profiles, CSV traces and correction-table exports are saved to the selected location. Diagnostic reports are copied to the clipboard. Startup failures may be recorded in `startup-error.log` beside the preferences file.

Firmware programming and restoration require an external programmer; Studio does not currently flash application HEX files. See the [firmware guide](../firmware/README.md) and [bench validation procedure](../docs/bench-validation.md).

[Project overview](../README.md) | [License](../LICENSE)
