# OpenSERVO42C Studio

> **Hardware-rework branch:** FOC / OPEN / UART mode selection and persistent mode settings are under development. Automatic power-on holding is temporarily disabled. The tracked HEX files are inherited from main, not new rework binaries. See the [hardware qualification plan](../docs/hardware-rework.md) before programming or energizing a controller.

> [!WARNING]
> **Experimental firmware — not ready for normal use.** This project is in early development. Motor control, calibration, electrical protection and hardware compatibility have not been fully worked out or validated. Further development and physical testing are required before the firmware can be considered reliable. Incorrect operation may cause unexpected movement, overheating, controller damage or loss of calibration data. Do not install these builds on a working machine or use them in production. Use the original Makerbase firmware for normal operation.

A desktop application for configuring, monitoring and tuning a SERVO42C running this project's custom firmware.

Studio communicates with the controller over UART and handles settings, live feedback, standalone motion, travel-limit teaching, PID response measurements and encoder calibration in one dark-themed interface. It is written in Python with Tkinter and uses pyserial for communication.

[Project overview](../README.md) | [Firmware](../firmware/README.md)

## Testing status and limitations

Studio is a development tool for this repository's firmware, not a configuration utility for stock Makerbase firmware. The interface exposes implemented functions, but their physical motor behavior is not fully validated. Calibration has failed with electrical protection trips, and serial timeouts have occurred during energized operation. Do not use Studio to arm, calibrate, tune or command motion until the underlying hardware and firmware issues are resolved. A readiness indicator is not a safety certification. See the [energized feedback investigation](../docs/energized-feedback-audit.md).

A software disable command is not an emergency stop. Use independent power removal; never rely on a serial connection to stop unexpected movement.

## Interface overview

| Page | What it does |
| --- | --- |
| **Dashboard** | Live operating state, mode, actual/target position, speed, load, faults and reference state. Selectable position, following-error, speed and load plots. |
| **Motion** | Select the controller mode, arm or disable output, acknowledge faults and send position, velocity, jog and torque demands. |
| **Motor setup** | Read, edit and apply Protection, PID, Motion, Drive and Travel settings. Save the active configuration to flash. |
| **Advanced / Teach travel** | Confirm a known reference, move the motor by hand with output disabled, capture minimum and maximum positions and apply inward margins. |
| **Advanced / Diagnostics** | Inspect calibration structure, encoder/ADC readings, board state, timing peaks, missed ticks, UART drops and storage status. |
| **Tuning / PID editor** | Adjust proportional, integral, derivative, deadband and output-limit values with sliders or numeric entries. Preview calculated output before applying. |
| **Tuning / Phases** | View measured signed phase currents and their vector. Stale samples are not plotted as live data. |
| **Tuning / Response trace** | Record controller-side samples, retrieve them and calculate response metrics. Export the recording to CSV. |
| **Tuning / PID trials** | Run controlled position moves, compare eligible trials and copy the best measured gains into the PID editor. |
| **Tuning / Gain search** | Generate supervised PID gain candidates within reviewed bounds. Apply a candidate explicitly and measure its response. |
| **Advanced / Calibration** | Collect a two-direction encoder sweep, generate a correction table, export it or program it into the controller. |

The connection bar remains available across all pages, including the Disable output command. **Copy full report** is available in the footer on every page. Paste the resulting plain-text report into a support conversation. It includes firmware readiness, current configuration, ADC continuity, acquisition registers and the last error. During an active sweep or flash transfer, or after link loss, the report explicitly distinguishes cached readings from live data. Serial port discovery, connection status and interrupted calibration/upload recovery are built into the application.

## Install and launch

### Windows

Install Python with Tcl/Tk included. Python 3.8 is the intended baseline for Windows 7 compatibility. Studio also runs in Python environments with newer compatible Python/Tk versions.

1. Download the repository ZIP or clone the repository.
2. Extract all files together.
3. In the repository root, run `setup_studio.cmd`.
4. Double-click `Start Studio.vbs` to launch Studio.

The setup script installs the pinned pyserial dependency. The launch script checks that Python, Tkinter and pyserial are available.

### Command line

From the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

## Connect to a controller

Use a serial adapter appropriate for the controller's UART electrical levels, with a common ground and TX/RX connected correctly. Studio uses 115200 baud and the custom firmware's versioned binary protocol. The original Makerbase serial protocol is different.

Select the serial port and click **Connect**. Studio identifies the controller and reads its state without automatically arming it or sending motion commands.

If communication is lost, Studio marks the connection state as unknown and blocks ordinary commands until recovery or reconnection. It does not automatically resend failed writes. A read-only request with no matching response is retried once using a fresh sequence number; report counters show how often this happens. A serial disable command depends on a functioning connection and is not an emergency stop.

## Diagnostic firmware

When connected to the acquisition image, Studio automatically opens Advanced → Diagnostics and refreshes the hardware snapshot approximately once per second. Motor commands and configuration writes are unavailable in this mode.

Rotate the shaft by hand to observe raw encoder feedback. Raw angle and calibrated angle validity are reported independently, along with calibration structure, ADC scaling and offsets, input pulse count, enable pin level and communication errors. A missing or invalid calibration table does not by itself mean the encoder has failed.

## Monitoring and motion

The Dashboard also shows a next-action hint based on feedback validity, faults and reference state. The Dashboard has large position, target, error, RPM and load readouts. It offers four graph views and selectable time windows from 10 seconds to 5 minutes. Freeze the plot to inspect its current history or clear it before another run. Export recent samples as CSV for further analysis.

Display and motion-input units can be selected independently:

| Units | Conversion |
| --- | --- |
| Counts | Native calibrated encoder counts |
| Degrees | 65,536 counts per 360° |
| Revolutions | 65,536 counts per motor revolution |
| Millimeters | Uses entered travel in mm per motor revolution |
| Inches | Uses the same travel value, converted to inches |

The plots and CSV data use controller-native counts, counts/s and normalized load (load graphs use percent). Linear units require the actual travel per motor revolution, including any gearing or transmission ratio.

The Motion page supports absolute position and relative-distance moves, reference zeroing, signed velocity commands, time-limited jog and torque commands. Select the relevant mode before arming. Converted motion values are confirmed before transmission.

## Controller settings

| Group | Adjustable parameters |
| --- | --- |
| Protection | Following/stall thresholds, stall speed and load, fault and clear dwell, protection policy |
| PID | Kp, Ki, Kd, deadband and output limit |
| Motion | Speed, acceleration, deceleration, jerk and curve type |
| Drive | Microsteps, maximum encoder delta, phase current, current gain, PWM limit, motor geometry, direction, trip current and EN polarity |
| Travel | Minimum and maximum absolute positions, limit enable |

Motor setup presents step angle, direction and enable polarity as readable selections, and calculates pulses/revolution and steps/mm from the editor values and entered travel. Current settings remain raw ADC units.

Use **Read controller** or **Read all RAM settings** before editing. Make the desired changes and select **Apply to RAM** in the relevant group. Select **Save current configuration to controller** to retain settings across power cycles. Saving invalidates the position reference. The save action checks external EN, output state, teaching and faults, then reads back the stored generation. Unapplied editor changes are not saved.

The profile export function records the controller's active RAM settings in a JSON file. Loading a profile only fills the editors; it does not send commands. Review the drive and travel values before applying them to a different mechanism. Profiles do not contain the encoder calibration table or the current position reference.

## Teach travel limits

1. Disable motor output and external EN.
2. Establish a known physical reference, enter its position in counts and confirm it.
3. Click **Begin teaching**.
4. Move the shaft or mechanism by hand to the minimum endpoint and click **Capture Minimum**.
5. Move to the maximum endpoint and click **Capture Maximum**.
6. Enter any desired inward safety margins and click **Apply taught limits**.
7. Save the configuration if needed and reestablish the reference after saving.

Encoder feedback remains active while output is disabled. The teaching page displays the current position and captured endpoints. You can cancel teaching without applying the new limits.

## PID tuning

Studio records controller-side traces of up to 160 samples at a selected interval. A complete position move should include a stationary starting point and enough observation time after the target stops moving.

Trace analysis reports:

- Peak and RMS following error.
- Overshoot.
- Settling time within the selected tolerance.
- Peak demand and load.

The PID Trials page compares repeated moves using the same start/end positions, drive and motion settings, protection configuration and observation window. Faulted, incomplete, saturated or unsuitable recordings are excluded from comparisons.

Four ranking objectives are available: Precision, Balanced, Speed and Low effort. Low effort is based on demand, not a sound measurement. Repeated trials with the same gains are ranked using their mean score.

The Gain Search page suggests further Kp, Ki and Kd combinations inside user-defined limits. Each candidate is reviewed and applied explicitly; Studio does not perform unattended automatic tuning. The best measured gains can be copied into the PID editor.

## Encoder calibration

**Development reference only:** the procedure below describes the intended workflow. Energized calibration is not presently recommended because current-feedback saturation and electrical faults remain unresolved.

The calibration page collects a forward and reverse motor sweep and constructs a 32 KiB encoder correction table from the recorded knots. The table can be exported as a binary file or uploaded to the controller with progress and verification.

Calibration requires a secured, uncoupled motor, appropriate current settings and independent power removal. From Dashboard select **Calibrate motor**. The commissioning screen refreshes readiness from the firmware; blocked checks include corrective instructions. Start the unloaded sweep when readiness passes, without saving settings or rebooting first. Studio manages the software inhibit; physical EN remains a veto. Normal operation still requires valid stored settings and a verified calibration at boot. The current field is in raw ADC counts and displays its percentage of the configured phase limit, not amperes. Start is disabled until checks pass, and the firmware checks again before energizing. After a successful sweep, choose Save & program calibration. Studio inhibits EN, checks that the drive configuration has not changed, saves the active settings, and writes and verifies the table. Reboot once after programming completes. Confirm calibration is valid in a fresh report before attempting movement. Keep a complete original flash backup before replacing the board-specific table. Do not interrupt power during programming. A new calibration invalidates the mechanical reference.

## Files and preferences

Studio saves serial-port and graph preferences locally. It does not persist motion commands between sessions. Configuration profiles, monitor CSV files, trace CSV files and calibration binary files are exported to a location of your choice.

The application is supplied as Python source with Windows setup/launch scripts. Firmware programming is performed separately with an external programmer.

## Source

`app.py` contains the graphical interface. The serial client and protocol codec are separate from calibration, settings profiles, unit conversion, trace analysis and gain-search modules.

See the [project license](../LICENSE) and [firmware README](../firmware/README.md).

### Connection recovery and Windows launch
If a connection drops, click **Connect / reconnect**. Studio closes its old serial handle after any outstanding transaction or urgent stop finishes, opens the selected port again, and performs read-only discovery. It never resumes an interrupted sweep, upload or motion. Previous error and report are retained on reconnect. Disconnect is queued if a read is in progress. Use `Start Studio.vbs` for a windowless launch or `start_studio.cmd` for dependency errors; the launcher starts `pythonw.exe` and exits. Startup exceptions are recorded under the Studio preferences directory in `startup-error.log`.

### Power-on holding (MOTOR 0.1.3)

This is implemented startup behavior, not verified hardware performance. Do not rely on automatic holding to secure a load or prevent movement.
A controller with its own saved settings and managed verified calibration automatically arms relative Step/Dir when EN permits and feedback is healthy. No PC connection is required. This can energize a commissioned motor on power-up; use an independent hardware stop and keep the mechanism clear. An uncalibrated controller, one with absolute travel limits, or a faulted controller does not automatically arm. Disable output before editing settings; a stop or fault cannot be automatically re-armed by the startup policy.
