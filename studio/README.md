# OpenSERVO42C Studio

![Studio dashboard preview](../docs/assets/studio-dashboard.png)

*Simulated telemetry shown for illustration.*

OpenSERVO42C Studio is the desktop application for configuring and controlling the SERVO42C over UART. It provides motor settings, reusable profiles, motion planning, encoder calibration, PID tuning, live graphs and diagnostic tools in one application.

## Installation

Download a [matching firmware and Studio package](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) from the Artifacts section of a successful workflow run and extract it.

### Windows

1. Install Python with Tcl/Tk support. Use Python 3.8 on Windows 7.
2. Run `setup_studio.cmd` to install the required dependencies.
3. Launch `Start Studio.vbs`.

If Studio does not open, run `start_studio.cmd` to see the startup error.

### Linux

Install Python 3.8 or newer and Tk support for your distribution. From the extracted project directory, run:

```sh
python3 -m pip install -r studio/requirements.txt
python3 -m studio.app
```

Your user account needs permission to access the serial device. Studio uses pySerial for communication.

## Connecting the controller

Connect a compatible USB-to-UART adapter using the appropriate logic levels, a common ground and crossed TX/RX connections. Select the serial port, baud rate and address in Studio, then click **Connect controller**. The port selector starts blank; use **Refresh ports** if your adapter is not listed.

The usual settings are 115200 baud and address E0. The available rates are 9600, 19200, 25000, 38400, 57600 and 115200; addresses range from E0 to E9. Match the settings shown on the controller. Some serial adapters do not support 25000 baud.

Connecting is read-only. Studio identifies the operating mode, loads the controller settings and begins monitoring without starting a movement or enabling output. If the controller requires its initial encoder calibration, complete that using the OLED menu first.

With matching recovery firmware, Studio can read diagnostics while the controller waits for current feedback, motor identification, encoder checks or calibration. Setup and motion controls stay locked during startup. The Diagnostics page reports the current stage and can copy it with the controller's fault readback.

### Multiple controllers

**Separate adapters.** Leave **Shared adapter** off. Click **New controller window**, then select that controller's port, baud rate and address. Controllers on separate adapters can use the same address.

**One shared adapter.** Install the matching shared-adapter firmware on every controller before joining the bus. Set each controller to a unique address at the same baud rate and verify the [full-duplex wiring](../docs/factory-candidate-validation.md#shared-uart-adapter). Select **Shared adapter** in Studio and connect the first controller. Click **New controller window** from that window. Studio fills in the same COM port and baud rate and suggests an unused address. Select the address actually configured on the second controller and click **Connect controller**. Connecting reads only the selected address. A controller without the BUS1 firmware capability is refused in shared mode and can still connect on a dedicated adapter.

The window title identifies the controller by port and address. On a shared adapter, Stop, Disable and active velocity lease renewal take priority over queued monitoring. A command already on the wire finishes or times out first. Disconnect the other windows on that adapter for mode changes, persistent settings writes and calibration. Change UART baud or address from the controller menu or through a dedicated connection.

Each window has its own monitoring, motion controls, jobs and local profiles. **Stop motion**, **Disable output**, **Disconnect** and closing a window apply to its controller. The other windows stay connected. Keep your original controller in Controller 1 to use its existing automatic mode profiles. Additional windows remember their automatic mode profiles separately for each selected port and address.

### Follow another controller

Connect the leader and follower through separate adapters or the same qualified shared adapter. The leader needs calibrated FOC or UART mode and Studio ownership. Use **Disable output** on a stationary leader to take ownership and turn its shaft by hand, or enable it for normal operation. Set the follower to UART and enable protected position hold. In the follower's window, click **Follow controller**, select the leader by port and address, and click **Start following**. You can reverse the following direction in the chooser.

Following copies changes in the leader's measured shaft position at a 1:1 ratio, using both current positions as the starting reference. Each correction is limited to a nominal 5° at one native pulse per tick, using the follower's selected acceleration profile. This is for slow positioning. Both controllers must provide healthy encoder feedback less than a second old. Loss of ownership, a reference change, an unsettled correction, or more than 45° of tracking error ends following. A correction already accepted by the controller can finish if communication is lost.

**Stop following** and **Stop motion** end following and stop any outstanding correction while retaining confirmed healthy hold. **Disable output** ends following and releases the follower's output. Following must be started again explicitly after any stop or disconnect.

## Workspace

The sidebar contains Dashboard, Motor setup, PID tuning, Live graphs, Calibration and Diagnostics.

Use the mouse wheel or scrollbar to move through longer pages.

## Dashboard

**Drive demand** shows the magnitude of the signed native control output as a percentage of the position-loop ceiling (±8,000 raw), with the signed raw value and maximum underneath. For example, 84 raw is 1.1%. This is a control-effort indicator, not measured torque, motor load, winding current or PWM duty. Direct torque requests have a separate ±1,000 raw command limit; the display always uses the same PID reference scale. OPEN mode does not use the closed-loop demand, and disabled or unconfirmed output is shown without a percentage. Graphs and CSV exports retain the raw telemetry.

### Operating modes

| Mode | Purpose |
| --- | --- |
| OPEN | External STEP/DIR control without closed-loop position correction |
| FOC | External STEP/DIR control with closed-loop encoder feedback |
| UART | Motor movements commanded over serial from Studio |

UART communication remains available for monitoring and configuration in OPEN and FOC. Direct movement controls are shown when UART mode is selected and confirmed by the controller.

Select the desired operating mode and click **Apply mode**. Studio establishes PC ownership, inhibits output, verifies shutdown, changes mode and restores its last applied or captured PC settings if available. OPEN and FOC remain inhibited after a change. Selecting UART arms the native enable request after the profile is restored and protection and calibration are confirmed. The controller holds the current shaft position when the configured EN policy permits output; otherwise Studio shows that it is armed and waiting for physical EN. If the safety checks fail, output remains inhibited. No movement command is sent when switching modes. Profiles and their disk baseline are checked before output is released. The native persistent settings path still interrupts holding torque; secure the load before changing modes.

### Enabling and stopping the motor

The green **Enable** button releases the PC inhibit. In OPEN, FOC and UART, EN L enables on a low input, EN H enables on a high input, and EN Hold ignores the pin. UART holds the current shaft angle when armed and enabled. The red **Disable** button disarms output regardless of the EN pin. A physical disable cancels active UART motion; interrupted continuous-motion leases retain a protective inhibit and require explicit Enable again.

The same Enable/Disable and Stop motion controls are available in Motor setup. Releasing a jog button, leaving the button with the pointer, or losing its focus requests a normal stop-and-hold rather than a motor Disable. If the stop or idle hold readback fails, Studio attempts verified output shutdown. A reported UART hold confirms the controller's state and gate readback only; physical restoring torque must be verified on the bench. Unapplied active settings block enabling. Studio confirms the first enable in each connection; enabling protection separately still requires consent.

The button changes to **Disable** when Studio's inhibit is released. The displayed motor status reflects the controller's actual enable, movement and fault state.

There are two different ways to stop a UART movement:

| Action | Result |
| --- | --- |
| Release a held direction button | Stops hold-to-jog movement and retains position hold |
| Stop motion | Stops incremental, absolute, hold-to-jog or continuous UART movement and retains position hold when verified healthy |
| Disable | Removes motor output |

A normal stop lets you move again without re-enabling the motor. Experimental raw torque is stopped by inhibiting output instead of assuming a safe hold reference. Stop motion does not interrupt an external STEP/DIR source; use Disable or stop that source. If the normal stop cannot be confirmed, Studio requests output shutdown. Communication failures during active PC-owned motion and expired continuous-motion leases trigger the protective shutdown path. No motion resumes automatically after reconnecting.

When EN is set to Hold, Disconnect and window close offer to retain a healthy stationary UART hold. Studio checks the stationary state again before closing. If local UART Disable has already made the link unavailable after the last verified stationary Hold state, Studio can close without sending commands after explicit confirmation that the current motor state is unknown. This exception is not available after uncertain movement or a requested Disable. Active motion must still be stopped and shutdown verified.

Support any mechanical load before disabling the motor. Use an independent hardware power cutoff during setup and tuning.

### UART movement controls

| Movement | Description |
| --- | --- |
| Increment | Move a specified angle or number of microstep pulses per click. |
| Hold-to-jog | Hold a direction button to move; release it to stop and hold position. |
| Absolute | Move to a specified position relative to the local zero. |
| Velocity (continuous rotation) | Click a direction button once to rotate continuously. Use Stop motion to stop rotation. |
| Torque (experimental) | Apply a bounded, time-limited raw control demand. The value is not a calibrated torque in N·m. |

For an increment, choose Degrees or Steps, then select a preset or enter a custom value. Steps are individual commanded microstep pulses, not full motor steps. Studio displays the pulse count, equivalent angle and pulses per revolution based on the controller's geometry and microstep setting.

Relative increments are limited to one revolution. Absolute positioning supports multiple revolutions in the selected coordinate units. Moves exceeding the native 102,400-pulse limit are split into monitored segments. Studio verifies each intermediate endpoint before sending the next segment, then reports whether the final position settled within tolerance. Speed is entered in pulses per auxiliary timer tick. Torque duration uses native timer ticks. Invalid movement parameters disable the movement controls until corrected.

With matching firmware, **Set zero** establishes a shared OLED and Studio position reference while inhibited or during a confirmed stationary UART hold. The firmware establishes zero after startup and successful calibration. Studio displays actual controller encoder position even before a shared reference is available, and confirms shared zero through controller readback. This does not alter the encoder calibration or motor-control coordinates. Older firmware uses a Studio-local zero instead. Enter absolute targets relative to the displayed zero.

The position display supports degrees, revolutions, millimeters, inches and encoder counts. Travel per revolution is the distance your mechanism moves during one motor revolution, in millimeters. For example, enter 8 for an 8 mm lead screw driven directly by the motor. This field appears when millimeters or inches are selected and is only used to convert display and position-command units.

## Motor setup

The settings page is divided into four tabs.

| Tab | Settings |
| --- | --- |
| System | Microsteps, direction, EN input mode, protection, interpolation, UART transport and other shared settings |
| OPEN | OPEN current and mode-specific control settings |
| FOC | FOC motor and control-loop settings |
| UART | UART motor and control-loop settings |

Disable output before writing controller settings. Edited values, controller readback and saved profile values are displayed separately. Modified fields are highlighted; hover over, focus or press F1 on a setting for its description and accepted range. The System tab groups motor, enable/protection, display and communications settings; additional read-only details can be expanded. When the motor is enabled, the System and active mode editors are locked. Click **Disable** at the top of Motor setup and wait for verified shutdown before editing. Inactive PC profiles can still be edited.

**Apply** writes the selected settings and verifies controller readback. The controller's factory settings are stored in flash. Saving a PC profile is a separate operation.

### Direction and fault recovery

With matching firmware, reversing the controller direction also reverses the displayed position, following error and Studio movement convention. In System, select the observed native positive shaft direction to label the movement buttons CW and CCW. Until verified on the bench, the buttons show positive and negative. CSV samples retain native coordinates.

Stall recovery defaults to Manual. The optional one-shot acknowledgement clears an isolated stall only after verified output shutdown. It never enables the motor, restarts a movement or clears unrelated faults.

### Named profiles

Each operating mode has its own profile library on the PC, with a default profile if no saved profile exists. Connection readback is not replaced by default values. Use the profile selector to load a saved configuration, create a new profile from factory defaults, or save and rename your own settings. Profiles can also be imported, exported and deleted.

For example, to retain your FOC configuration while adjusting UART:

1. Open the FOC tab and use **Read active values**.
2. Save the configuration under a profile name.
3. Disable output and switch to UART.
4. Select or edit a UART profile.
5. Click **Apply to controller**.

The controller has one shared native settings record. When changing modes through Studio, it restores the last applied or captured settings for the destination mode. Selecting a named profile only loads its values into the editor; it does not write them to the controller. Changing modes through the OLED does not load PC profiles.

Undo, Redo and Restore defaults apply to the current editor only. Each tab has its own edit history. Restoring defaults does not reset the controller or write to flash. System defaults retain the current protection setting. Save or apply explicitly when ready.

Unsaved edits are retained during a reconnect. If fresh readback conflicts with an existing System draft, reload and review the settings before applying. Profile files are protected against silent replacement if they become unreadable or change on disk.

### Current and gain settings

OPEN Ma is stored as a native index from 0 to 12, corresponding to 0–2400 in steps of 200. The original OPEN control path adds 600 raw units for nonzero values. The SERVO42C hardware is rated for 3 A; this setting is not a measurement of winding current.

FOC and UART regulate current through the factory control loops. OPEN Ma is not a current limit for either of those modes. Position Kp, Ki and Kd use the factory Q9 format. Current-loop gain and PWM limit are separate native settings.

Protection must be enabled for Studio-controlled movement. If protection is off, Enable in UART mode offers to turn it on with confirmation. Studio does not silently turn protection off.

### Changing baud rate or address

Use the UART transport controls on the System tab with output inhibited. Change one setting at a time. Studio sends the setting once, then checks communication at the new endpoint and updates the connection bar when confirmed. If communication cannot be restored, check the controller's OLED menu and reconnect manually. Older firmware may require setting both values onboard.

## Motion planner

Open **Motion planner** from the UART movement controls or the UART setup tab. The planner has two previews.

### Native preview

The native preview uses the connected motor geometry, microsteps and the firmware's pulse scheduler to calculate a finite move. Set the travel distance, pulse rate, curve, acceleration and deceleration, then inspect the position, velocity and acceleration graphs.

Available profiles include Constant, Trapezoid and S-curve. Independent acceleration and deceleration are supported by the current firmware; older versions use linked ramps.

Select **Apply to motion / jog** to copy the preview settings to the dashboard and select Increment. Applying a preview does not enable output or move the shaft. Click a direction button to execute the move. The direction button determines the direction, regardless of the direction shown in the preview.

Save frequently used distance, rate and ramp settings as named motion presets. Selecting a preset loads a preview without moving the motor.

### Design preview

The design preview works in revolutions, RPM and acceleration/deceleration limits. It calculates the acceleration, cruise and deceleration portions of a move, reducing peak speed for short moves where necessary.

After independently confirming the native auxiliary timer frequency, convert a design into a supported native motion profile. Studio displays the resulting quantized pulse rate, travel and duration before you apply it.

A passive timer-frequency estimate can also be obtained during a stable UART velocity run. It is displayed for reference; converting to physical speed units requires independently confirmed timing. Native timing confirmation is cleared if the relevant controller configuration or connection changes.

Export either preview to CSV. Native exports contain commanded pulse data by timer tick; design exports contain sampled commanded position, velocity and acceleration. These graphs describe the requested motion, not measured shaft response.

## Live graphs

The Dashboard and Live graphs page share the same recorded samples. Select a view and time range to inspect:

- Multi-turn encoder position and the requested absolute target.
- Following error.
- Estimated shaft speed in RPM.
- Raw drive demand.
- Current vector: a circular ADC-plane plot with a live arrow and sample trail.
- Both ADC feedback channels.
- Electrical phase index.

**Current vector** is available in the Dashboard graph picker and its own Live graphs tab. Set the time window, automatic or fixed radius, line/point trail, and concentric rings independently of the time-series graphs. Pop out the vector into a resizable window with the same controls. The two axes show startup offset minus ADC feedback in raw counts; magnitude and angle describe that ADC plane, not calibrated winding current or rotor angle. Invalid references, disabled gates, faults and link gaps suppress the live arrow. Existing raw ADC telemetry is reused; startup offsets are read at connection/full refresh, so ordinary polling requires no additional requests.

Live graphs has individual tabs for each trace. Each tab has its own time window and Y-axis scaling. Position and following error also have independent display units; the other graphs use their appropriate fixed units. Use **Pop out** to open the same view in a resizable window. All views share recorded samples. Hover for cursor readouts; statistics appear below each graph.

| Y scale | Behavior |
| --- | --- |
| Auto | Fits the recorded values. |
| Include zero | Keeps zero within the visible range. |
| Minimum span | Sets a minimum vertical range so small variations are not magnified excessively. |
| Manual range | Uses the entered minimum and maximum. |

Custom scaling uses each graph's own units and affects only that graph. Grid spacing and numerical precision adapt to the visible data. Missing readings interrupt the trace rather than being treated as zero.

Use Freeze to inspect a captured view, Clear to remove the recorded trace, or Export CSV to save the available samples. Clearing the trace does not set the motor position to zero.

Live telemetry polls prioritize responsive feedback and check the controller's status on each cycle. Full settings are read on connection, explicit refresh or configuration changes. Studio uses a 35 ms inter-poll gap at 57600 baud or above and 100 ms at lower rates. Routine monitoring also refreshes noncritical diagnostic fields (stored OPEN Ma, PWM limit, raw target and secondary raw encoder/feedback readouts) approximately once per second when not renewing a motion lease; cached diagnostic fields are identified in the full diagnostic report. Live plotted feedback, geometry, mode, motion and protection checks stay in the main acquisition cycle. Idle calibration progress is reused only while the live state is unchanged. The idle gap increases modestly on a slow link to limit serial load, while leased motion retains its normal timing. A failed routine acquisition stops issuing further telemetry requests immediately; explicit diagnostic reads still support partial results. Studio requests finer Windows timer resolution during the serial session while retaining the required UART receive-turnaround interval. The actual sample rate depends on the serial adapter, controller and host; the graph caption reports measured acquisition cadence, not firmware control-loop frequency.

Matching firmware advertises the MON1 grouped monitor interface. Studio automatically combines selected current diagnostic fields into existing four-byte responses and repeats fresh mode, drive and gate checks before accepting each acquisition. Older firmware continues using scalar reads. Values that cannot be represented exactly in a grouped response are read individually. A failed group transaction is not automatically retried. The Dashboard shows measured monitor Hz and acquisition time, and the diagnostic report records the number of transactions and cached fields. Fast telemetry is indicated when the grouped interface is active. The actual refresh rate depends on the serial adapter, baud rate, OS and controller; the displayed rate is not the motor-control interrupt frequency.

Display units, graph range, window size and finite profile shape are remembered between sessions. Motion rate and raw demand start at conservative defaults.

### Electrical and current feedback

The Electrical phase tab includes electrical phase, raw ADC channels, control demand and stored OPEN Ma readouts. The Current feedback tab includes the electrical-reference capture and current calibration worksheet.

Use **Read electrical reference** to capture the factory ADC zero offsets and signed offset-minus-sample values on compatible firmware. The latest explicit capture is included in the diagnostic report.

The **Current calibration worksheet** fits a conversion from ADC difference counts to independently measured winding current. Enter at least five signed measurement pairs per channel spanning both polarities and near zero. Studio reports the fitted scale, intercept, residuals and measured range. It rejects invalid fits and does not extrapolate beyond the measured range. Export the worksheet data to CSV when needed.

This worksheet is a PC-side analysis tool. It does not change the controller's current limit or convert raw torque into N·m. Use appropriate independent winding-current instrumentation; supply current and sequential UART ADC readings alone are not sufficient to calibrate phase current.

## Encoder calibration

For initial calibration, use the controller's onboard Calibrate menu if serial communication is unavailable.

Once connected, the Calibration page can start the sweep, display progress and read the 200 stored records with output disabled or during idle UART hold. Read errors identify the failed condition or record. Save the table as CSV or a checked JSON calibration archive with assembly label and geometry. Inspect a saved archive to validate its structure and checksum. Inspecting a file never writes to the controller. Calibration is specific to the exact motor, controller and encoder alignment.

To restore an archive, disable output, click **Inspect saved file**, select the JSON archive and check its assembly label and geometry. Click **Restore selected file** and confirm the exact assembly label. Studio requires a compatible controller with output inhibited, transfers all 200 records to RAM and reads them back before committing. The controller validates the sequence, rebuilds the native lookup table, and Studio reads back the committed records. No automatic enable follows restoration. Cancellation before flash commitment preserves the old calibration; a power interruption during flash programming may require recalibration. Keep an independent backup and do not disconnect power during commit.

The live encoder panel shows the raw 14-bit sensor reading, calibrated angle and native multi-turn position when available. These are sequential UART readings, not simultaneous measurements of calibration accuracy.

The calibration procedure moves the shaft even while normal output is inhibited. Disconnect the mechanical load, secure the motor and keep a separate power cutoff available.

## PID tuning

The PID tuning page shows current gains and directly edits the same Kp, Ki and Kd values as the active FOC or UART profile. Disable output, edit the gains and use **Apply PID gains**. Other pending mode settings must be reviewed in Motor setup first. Automatic tuning requires UART mode, calibrated protected output and PC ownership; use inhibited output or confirmed stationary hold.

Choose what the tuning tests should prioritize:

| Objective | Emphasis |
| --- | --- |
| Precision | Following error and overshoot |
| Balanced | Accuracy, settling and control effort |
| Speed | Faster response and settling |
| Quiet (effort proxy) | Reduced corrective control effort |

Choose **Quick** to compare proportional gain adjustments in up to five pairs of moves, or **Thorough** to compare P, I, D and combined adjustments in up to ten pairs. Select **Start automatic tuning** and review the movement confirmation. Each pair consists of forward and reverse 10-degree moves. Baseline and promising results are repeated.

The results include position, error and demand traces, RMS error, overshoot, settling time and control effort. Select a trial and direction to compare its measured response with the original gains and commanded position target. These are actual host-sampled measurements, not predictions of untested gain values. Export the trial samples if you want to retain them.

Trial gains are temporary. The original gains are restored. If the trial began in a confirmed stationary hold, Studio attempts to restore that hold only after successful completion and fresh safety readback. Otherwise output remains inhibited. Cancellation or failure does not restore hold. Use **Review recommended gains** to load the recommendation into the shared UART editor after checking the tested settings. Review on the PID page, apply the gains and save the named profile separately.

### Performance test

Run the performance test to measure three forward/reverse 10-degree response pairs using the existing gains. It reports endpoint repeatability, response metrics and recorded traces without adjusting gains. The same motion checks and cancellation behavior apply.

## Diagnostics

The Diagnostics page provides detailed controller status, native settings, fault information, a read-only serial console and recent UART traffic. Copy or save a report to share when troubleshooting. **Copy active errors** on the Diagnostics page copies current controller faults, calibration and storage faults, warnings, and the last recorded connection or interface exception. Cached fault readback and past exceptions are labeled separately. It also works after a failed connection and sends no serial commands.

| Symptom | Checks |
| --- | --- |
| Cannot open the port | Confirm the serial port and close other programs using it. Failed connection attempts retain the selected port and traceback in both diagnostic copy options. If an initial read-only handshake fails on an open serial handle, Studio makes one bounded fresh-handle attempt on the same port. No settings or motion writes are replayed. |
| No controller reply | Check power, startup/calibration completion, TX/RX, ground, baud and address. |
| Settings unavailable | Confirm the connection and disable output before applying changes. |
| Motor will not enable | Check calibration, protection, fault status and EN configuration. |
| Output state unknown | Use the independent hardware cutoff if needed; do not rely on the last displayed state. |

[Project home](../README.md) · [Firmware](../firmware/README.md) · [Build instructions](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/main/development/firmware/README.md)

Long traces use a pixel-width drawing envelope that retains local minima and maxima. Recorded samples, cursor inspection, graph statistics and CSV exports remain full resolution; the renderer does not invent or discard measurement data.
