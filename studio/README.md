> [!IMPORTANT]
> **Development foundation: pinned R02.** The controller successfully booted and calibrated with the factory-derived R02 candidate. Its exact image is [pinned here](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/41fb67ea5d99c4db4c120f606cdfae265eb1f674/firmware/factory-core/FACTORY-CORE-R02-application.hex), SHA-256 `91ae9970a67820764909e11d063db1ef0b079f250103ef67c78f777991425086`. The independent MOTOR runtime failed physical testing and is no longer the development foundation. Do not flash its images for this integration. The full Studio code and MOTOR feature implementations remain available for incremental migration.

# OpenSERVO42C Studio

The current native test software is on hardware-rework. In a fresh controller's factory defaults UART is disabled (baud zero); set UartBaud to 115200 and UartAddr to E0 in the controller's menu and allow startup to complete. Studio's UART settings also support the other original menu values. Echo detection uses only a read-only identity request. Optional encoder/graph readings may be unavailable without invalidating confirmed control state.

Desktop configuration and diagnostic software for OpenSERVO42C firmware on the MKS SERVO42C.

> [!WARNING]
> The motor firmware is experimental. Use BRINGUP for passive diagnostics; do not perform energized calibration or motion until the electrical feedback issue has been resolved and hardware qualified. Serial disable is not an independent emergency stop.

## Installation

Download the matched **R02-matched-development-<commit>** package from the [R02 integration workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml). Connect controller uses native R02. See [native R02 features and operating boundaries](#native-r02-features) below. The older sections describing independent MOTOR remain historical references only.

**Windows:** Install Python with Tcl/Tk. Python 3.8 is the intended Windows 7 baseline; actual Windows 7 behavior has not been verified for every current build. Run `setup_studio.cmd` once, then double-click `Start Studio.vbs`. If startup fails, use `start_studio.cmd` for dependency messages.

**Linux or terminal:** From the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

Studio is supplied as Python source and launch scripts, not a standalone installer.

## Connecting

Use a voltage-compatible UART adapter, confirm TX/RX/GND wiring, select the COM port and click **Connect controller**. MOTOR opens the full Studio interface; BRINGUP opens diagnostics. Connection is read-only. The separate **Factory reference** button uses the factory-derived UART protocol at 115200 baud, address E0.

If a cable is disconnected or communication fails, the controller state becomes unknown and ordinary commands are blocked. Reconnect after independently verifying the motor state. Failed writes are not automatically retried and interrupted operations do not resume automatically.

## Workspace

| Page | Purpose |
| --- | --- |
| Dashboard | Position, target, following error, RPM, load and recent graphs |
| Motor control | FOC, OPEN and UART mode selection and motion controls |
| Motor setup | Protection, PID, motion, drive and travel settings |
| PID tuning | Gain editor, response preview and tuning tools |
| Response trace | Controller-side data recording and CSV export |
| Calibration | Readiness checks, encoder sweep and correction table |
| Travel limits | Teach physical endpoints with motor output disabled |
| Phase feedback | Signed winding-feedback readings |
| Diagnostics | Hardware status, test guide, reports and BRINGUP capture |

The connection bar and Disable output command remain accessible. An independent hardware stop is required for motor operation.

## Diagnostics and BRINGUP

When BRINGUP is detected, normal motion and configuration pages are unavailable. The Diagnostics page updates approximately once per second.

- **Read hardware and timing snapshot:** inspect the current hardware readings.
- **Inspect calibration:** check the correction table and encoder status.
- **Copy full report / Save report (.txt):** collect available readings, register data and recent errors. Cached information is labeled when live reads are unavailable.
- **Capture 5 s bench CSV:** BRINGUP-only host snapshots for comparison with scope observations. Not a high-speed waveform.
- **Testing & issue guide:** expected results, how to identify measurement points, scope precautions and reporting instructions.

Rotate the shaft by hand to observe the raw encoder angle. Missing calibration is different from a failed raw encoder. The ADC values are raw counts, not amperes or calibrated supply voltage. Read the guide before connecting measurement equipment. Exact probe points depend on board revision.

If readings are unexpected, stop any unsafe testing, save a report and check [GitHub Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues). Include build commit, OS, hardware revision, motor and supply, steps to reproduce, expected versus observed behavior and relevant files. Review for private details; never attach full factory dumps or device identity.

For repeatable external STEP/DIR tests, use the separate [SERVO42C Bench Tester](../tools/SERVO42C_Bench_Tester/) on the Arduino COM port. It can bundle Studio reports and scope images with the generated pulse log.

## Motor setup

The following functions describe the development interface, not hardware-qualified operating instructions.

Read the current settings before editing. **Apply to RAM** changes the running configuration; **Apply & save** verifies the group and saves the active configuration. Saving invalidates the mechanical reference. Unapplied editor values are not saved.

| Group | Settings |
| --- | --- |
| Drive | Motor step angle, microsteps, direction, enable polarity, current and PWM limits |
| Protection | Following-error and stall thresholds, dwell times and policy |
| PID | Kp, Ki, Kd, deadband and output limit |
| Motion | Speed, acceleration, deceleration, jerk and profile |
| Travel | Absolute minimum, maximum and enable |

Drive setup calculates pulses per revolution and steps/mm from motor and transmission settings. Importing a JSON profile fills the editors only. Exported profiles contain active configuration, not calibration tables or the mechanical reference.

## Monitoring and motion

The Dashboard supports position, error, speed and load graphs with selectable time windows, freeze, clear and CSV export. Host sampling rate is displayed; these graphs are not PWM-rate measurements.

Position can be displayed in counts, degrees, revolutions, millimeters or inches. Motion units are selected separately. Linear units require the actual travel per motor revolution, including gearing. Native calibrated resolution is 65,536 counts/revolution.

FOC and OPEN follow external Step/Dir pulses. UART mode offers position, velocity, jog and torque commands. The selected mode must match the controller before arming. Automatic startup holding is disabled in the current development build.

## Travel limits

After hardware qualification, disable output and external EN, establish a known physical reference, begin teaching, move the mechanism by hand to each endpoint and capture the minimum and maximum. Enter inward margins, apply the limits and save if needed. Reestablish the reference after saving. Software limits cannot replace physical stops.

## PID tuning

The PID editor accepts Q12 gains (4096 = 1.0), deadband and output limit. Its calculated preview is an illustration of PID contributions, not a prediction of motor behavior.

Controller-side traces contain up to 160 samples at a selected interval. Analysis includes following error, overshoot, settling time and demand. PID Trials compares suitable recorded moves; Gain Search proposes gains within reviewed bounds. It is supervised, not unattended automatic tuning. Faulted or incomplete traces are excluded from ranking.

## Encoder calibration

Energized calibration is not recommended in the current development build. The intended procedure uses an unloaded secured motor, readiness checks, a forward and reverse sweep, correction-table generation and explicit verified programming. Preserve the original full flash first. The current setting is in raw ADC counts. Programming invalidates the mechanical reference. Never increase current or bypass faults to force a sweep.

## Files and recovery

Studio saves serial and graph preferences locally. Reports, configuration profiles, CSV traces and correction-table exports are saved to the selected location. Startup failures may be recorded in `startup-error.log` beside the preferences file.

Firmware programming and restoration require an external programmer; Studio does not currently flash application HEX files. See the [firmware guide](../firmware/README.md) and [backup procedure](../docs/hardware-rework.md).

[Project overview](../README.md) | [License](../LICENSE)

## Settings comparison and calibration graph

Read controller or Read all RAM settings establishes the readback baseline. Apply to RAM now reads the group again and requires an exact match; Apply & save reports a RAM success separately from a flash failure. Compare settings shows previous distinct readback, latest readback and draft. Previous → editor only never sends a command. Readbacks reset on disconnect/reconnect. The PID preview can overlay previous and latest verified outputs on the same synthetic error trace. The Sweep graph shows measured forward/reverse raw encoder samples, unwrapped for display, with the ideal relative movement line. The graph does not modify the sweep or authorize LUT programming.

See [factory settings coverage and commissioning audit](../docs/factory-parity-audit.md). The custom UART protocol uses fixed 115200 baud; factory baud/address, OLED sleep, factory interpolation and automatic origin return are not implemented as writable settings in MOTOR. Do not use factory-core UART commands with MOTOR.

### Inline comparison (0.1.12)
Last verified RAM values and previous distinct readbacks appear beside existing fields; an asterisk indicates a draft differs from readback. Calibration plots the forward/reverse measured sweep within the existing commissioning page. There is no comparison or sweep pop-up. RAM readback does not prove persistence; save result and generation remain separate.

## Motor current (Ma)
Motor setup displays the nominal mA command above all settings subtabs. Read retrieves current; select a 200 mA factory-style step or type a permitted integer. Apply changes only the live phase current request/cap; Apply & save also persists all applied RAM settings. Factory Ma stores index × 200; MOTOR uses nominal command numbers, not a calibrated physical amperage conversion. Custom regulation and OPEN/FOC behavior differ from stock. Existing trip must exceed the request, which is capped at 2047. Trip, PWM and gain are not increased automatically. No motion starts. The advanced Drive editor shares the same value.

## Unified configuration view
Motor setup is one scrollable view with motor current, operating mode, step angle, microsteps, direction, EN, current/PWM limits, motion, protection, PID and travel settings. Native wire values remain unchanged: speed/acceleration/jerk use RPM-based units, PWM uses percentage, protection uses degrees/RPM/percent, gains use decimal ratios, travel uses revolutions. Native ADC trip and nominal Ma remain distinct from measured amps. Read all is read-only. Apply changed settings verifies the entire baseline, writes only changed groups, and verifies each response. Apply & save all persists only after all requested groups/mode verify. On partial failure the verified groups are reported, flash is not saved, and a new read is required. No automatic writes or motion. Existing tuning, calibration, monitoring and diagnostics views retained.

## Diagnostic serial console
Diagnostics now contains a live protocol console with optional large window. Both share one captured history and the existing serial worker. Select Important (default; excludes routine poll traffic), Console, Errors, Background polling, All decoded, Raw RX chunks or Everything. Search command names, values or hex bytes; HEX shows complete frames; Pause freezes display only, Follow scrolls to latest. TX is an attempted write, RX matched/ignored distinguishes replies and echoes. Raw chunks are transport reads, not necessarily complete frames. Copy filtered includes all retained matching records, Save all log includes raw bytes and connection events. Bounded recent and important rings retain important exchanges separately; eviction counts disclose history limits. Copy full report appends a recent important tail and recent polls. Logs retained across disconnects until Clear log or application exit.
Send symbolic names, decimal/0x opcode and native integer arguments (e.g. GET_DRIVE, GET_FAILURE, SET_RATE 0 0). Read commands need no write permission. Writes require Allow writes and confirmation; configuration writes use existing verified setup transaction. Motion commands use native firmware guards, do not automatically release EN or retry. Calibration/LUT/teaching/trace operations remain in dedicated workflows to avoid desynchronizing Studio. Console is blocked while workflows own the link; recovery allows diagnostic reads only. No stock UART protocol emulation or extra serial port.

## 0.1.13 commissioning correction
Factory default Ma is 1200 and its calibration requests 3000 in the recovered code. The current request is not a calibrated measurement in mA. New blank-settings fallback uses 1200 nominal command, but still cannot arm until commissioned; saved configurations are never silently increased. MOTOR 0.1.13 permits commands through 3000 independently of the ADC cutoff. The physical current conversion, PWM ceiling and current trip remain unverified; the existing 600 raw cutoff and 300 compare default are not raised. The separate direct-torque command still has its 2047 safety limit. Legacy firmware retains the old Ma selector range. Saved calibrated FOC with physical EN asserted may perform a one-time guarded startup hold; EN Hold requires explicit ARM, and invalid calibration, missing settings, faults or enabled travel limits block startup hold. Do not assume the physical motor is qualified from these changes.

### 0.1.13 Studio commissioning checks
The GUI fixture identifies as 0.1.13 and uses the native settings dispatcher with a RAM-only flash emulator. The GUI test exercises the 3000 command, saves 1200 without modifying trip/gain/PWM, batch-saves motion settings and reads the calibration limit. Calibration has Use motor current (read-only; explicitly confirm before sweep). Enable checks fault/feedback/storage/reference interlocks before releasing setup inhibit, and restores inhibit on a known ARM rejection. No automatic write retry. Physical calibration and winding current are not validated by the fixture.

## Motor control workspace
One sidebar navigation, one mode selector on Motor control. Motor setup contains configuration and a link to Motor control; batch configuration no longer applies a mode draft. Select FOC/Open for external STEP/DIR (no PC-generated steps with the current protocol), UART Position for relative forward/reverse distance or an absolute target, UART Velocity for signed RPM with Stop, UART Jog for timed RPM with Stop, or experimental UART Torque. Apply mode while disabled, confirm a mechanically safe zero for UART/Open, then explicitly Enable. No automatic ARM or mode change. Relative moves check live PID deadband and travel limits, velocity/jog check live speed limit. Default quick inputs are 10 degrees, 5 RPM, 250 ms jog; these are editor defaults, not automatic commands. Velocity is continuous and loss of serial does not guarantee stopping. Independent hardware stop remains required. Current ADC saturation/serial-loss investigation is unresolved; these UI changes do not certify powered operation.

### Streamlined Dashboard
Manual rotation is now directly on Dashboard, always visible independent of selected mode. Enable PC control performs an explicit, temporary handover to UART Jog and verifies interlocks; no automatic reference, save or motion. Forward/reverse issue bounded timed jogs, STOP disables output. Settings load automatically on connect/reconnect, no Ma-specific read/write buttons, one Apply/Save toolbar. Advanced motion retains the original mode-specific options. No automatic hardware qualification. Fault 8 stays latched until a valid calibrated angle is available; user must not bypass it.

### Offline recovery from a known-good original backup
Calibration → Create recovery HEX from factory backup is local-only and works disconnected. It checks a complete 64 KiB backup, original valid calibration and geometry, the bundled MOTOR HEX checksum and application range. The output contains the new application, native v3 settings records in both slots (explicit current command, nominal units, Hold, UART Jog, calibration CRC, no travel limits), and unchanged original board-specific 0x7A00–0xFFFF data. Retain original backups; never share the private output or use it on another motor/magnet/controller. No automatic flash or power. Native fixture boots the generated records and validates the actual C LUT check and Dashboard command path. No physical current/torque or in-application flash validation is implied. Calibration now primes with output off for 500ms and aborts before gate opening if no status contact, and setup never silently ACKs recovered faults.

## 0.1.16 Dashboard and calibration correction
All operating mode selection, enable/hold, zero/reference, forward/reverse, stop and mode-specific motion inputs are on Dashboard. PC jog is an explicit temporary UART Jog handover; external FOC/OPEN do not accept native serial movement commands. Enable / hold arms the selected live mode, not merely EN permission. Settings auto-read on connection and recovery, one Apply/Save toolbar including Ma. No duplicate motion workspace. Calibration first-window handling shares OS_CAL_START_WAIT with the sweep (previous target compared stale 1210 to 1700); native regression exercises zero first-window completions followed by full-rate windows. Studio checks active calibration every 100ms and immediately after START, reports actual abort fault and first-failure codes without hiding or automatically acknowledging faults. Physical saturation and motor holding torque still unverified.

Calibration Start now verifies settings storage while inhibited, before CAL_START. A failed save prevents excitation and leaves the real flash diagnostic visible; the subsequent verified table write remains explicit. PC jog may establish local zero with explicit consent only while off, healthy and travel limits disabled; it does not overwrite a valid reference or bypass the firmware ARM checks. This removes a separate setup operation for an uncoupled motor. Physical flash write acceptance and prior powered ADC saturation are not established by host tests.


## Native R02 features

The native connection retains the original Studio layout. Use the matched package, not the archived MOTOR executable or firmware.

| Page | Native functionality |
| --- | --- |
| Dashboard | Native encoder position, following error, estimated RPM, graph/CSV, session-relative zero, motor enable/disable, OPEN/FOC external STEP/DIR, UART position, leased velocity/jog and experimental raw torque |
| Motor setup | Read automatically on connect, verified persistent current, microsteps, EN, direction, protection, interpolation and native gains; import/export PC configuration profiles |
| PID tuning | Supervised bounded trials, native Q9 gains and recommendation; no automatic persistent changes |
| Response trace | Constant, trapezoid and S-curve finite profiles; host-sampled graph and CSV |
| Calibration | Native sweep, progress, cancel, board-specific knot read/plot/export. Initial startup calibration remains on the controller menu. |
| Phase feedback | Native raw ADC feedback and phase index; not calibrated amperes |
| Diagnostics | Native selector readback, bounded serial frame/error log, copy/save reports and read-only native serial console |

The native console accepts `8D <hex selector>`; ordinary commands and writes use the dedicated verified controls. Do not send MOTOR protocol commands to R02. A disconnect or reconnect of an active PC-owned session requires confirmed shutdown; a standalone read-only session is not taken over. Independent hardware cutoff remains required.

Not part of this R02 scope: travel limits, arbitrary raw writes, direct firmware programming from Studio, calibrated torque in N·m, controller-side high-rate traces, or the retired independent MOTOR recovery-image conversion. Native firmware updates require an external programmer and verified full same-board backup. With Studio disconnected, Calibration → Prepare R02 recovery HEX can combine the matching application with two identical independent complete backups of a recognized stock or calibrated R02 application. It preserves every reserved byte and never overwrites the backups. It does not program the controller or change saved startup behavior. Windows Python 3.8 automated testing is not a physical Windows 7 test.


Native connection does not require an exact revision number. An unknown revision with the rework capability signature and valid native control state supports normal controls; other recognized native diagnostics remain readable without unverified writes. The controller now exposes UartBaud and UartAddr in restricted menus and starts normal UART at 115200 if saved baud is zero; a magnet lock remains a hardware fault lockout.

### Separate controller modes and settings profiles
UART is the monitoring/configuration transport in all three operating modes; OPEN and FOC keep native STEP/DIR control. Dashboard Mode selects the actual controller mode; the UART movement selector independently chooses Position, Velocity, Jog or experimental raw torque. Motor setup provides System, OPEN, FOC and UART tabs. Mode profiles are stored in the PC's preferences directory; the controller still has a single shared factory settings record. Capture the original FOC values before editing other modes, save each profile, and switch modes through Studio to restore the selected profile with output inhibited. Onboard-only mode switching does not restore PC profiles. No profile is written automatically on connection. Check the connected motor before applying any saved profile.
