# OpenSERVO42C Studio

OpenSERVO42C Studio is the desktop configuration, monitoring and control application for the custom SERVO42C firmware. It uses a dark interface and communicates through the controller's native UART.

> Experimental software and firmware. Use independent hardware power removal during motor testing. Serial Disable is not an emergency stop.

## Installation

Download the complete [matching firmware and Studio package](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) and extract it into one folder.

**Windows**

1. Install Python with Tcl/Tk support. Python 3.8 is the intended Windows 7 compatibility baseline; actual Windows 7 operation remains to be verified.
2. Run `setup_studio.cmd` to install the serial dependency.
3. Open `Start Studio.vbs` to launch without a console. Use `start_studio.cmd` for startup troubleshooting.

**Linux / terminal**

From the project root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

## Connection

Select the COM port for the controller's voltage-compatible UART adapter. Use **UART settings** to match the onboard baud rate and address, then **Connect controller**. Defaults are 115200 and E0. Set UartBaud/UartAddr on the controller if necessary, and complete initial onboard calibration before expecting normal UART communication.

Monitoring and settings do not require UART motor-control mode. Studio checks actual protocol responses and supported capabilities instead of requiring an exact firmware revision. If essential control state cannot be verified, motion and configuration writes remain disabled. No settings or motor movement are sent automatically on connection.

## Dashboard

The operating mode selector changes the physical controller mode. Disable the output before applying a mode change. OPEN and FOC use external STEP/DIR; UART has a separate movement selector.

| UART movement | Direction button behavior |
|---|---|
| Position | One selected full-step increment; Hold runs while pressed |
| Velocity | Continuous leased movement until stopped or renewal fails |
| Jog | Bounded movement using speed and duration |
| Torque (raw) | Experimental bounded signed demand |

Position also supports absolute movement relative to a session-local zero. Select constant, trapezoid or S-curve profiles in Response trace. Speed is expressed in native pulses/tick, and jog duration in native ticks, not milliseconds. Finite increments are limited to one revolution per command. Hold release disables output. Enable is an explicit operation; Stop/Disable remains available.

Live graphs display native encoder position and estimated speed where valid feedback is available. OPEN does not provide the same calibrated encoder reference as closed-loop operation. Blank readings indicate unavailable data.

## Motor setup

| Tab | Editable values |
|---|---|
| System | Operating mode, microsteps, EN mode, direction, protection, interpolation |
| OPEN | Current index, Kp, Ki, Kd, current-loop gain, PWM limit profile |
| FOC | Independent profile for the same fields |
| UART | Independent profile for the same fields |

The mode tabs store profiles on the PC, not as three separate onboard flash records. Values are native raw units: current index 0–12 corresponds to nominal increments of 200, position PID uses Q9, and PWM limit is a native compare cap. Not every field affects every operating mode.

### Editing and switching profiles

1. Connect in the desired mode and open its settings tab.
2. Use **Capture active values** to copy its actual current configuration.
3. Edit the required settings and use **Save profile** to keep them on the PC.
4. Disable the motor, then use **Apply to controller** to save and write the active mode's selected settings.

Switching modes through Studio restores the saved target profile, if one exists. The outgoing configuration is captured if no profile for it exists. To preserve an existing FOC tune, capture and save it before tuning UART. Onboard-only mode changes do not restore PC profiles. No profile is applied on connection. Profiles are local to the Studio preferences directory; verify the connected motor before using saved values.

## Calibration and tuning

The Calibration page uses the original factory sweep. Perform initial calibration onboard if UART is not yet running. Subsequent sweeps can be requested from Studio with ordinary output inhibited; the sweep itself energizes the motor. Use an unloaded motor and independent cutoff. Progress and committed calibration knots can be inspected and exported.

PID tuning runs bounded native UART trials. Recommendations are not automatically written to flash; copy the recommended gains into the UART profile and review before applying. The motor and current settings must be appropriate for the trial.

## Diagnostics and recovery

- Native diagnostic values, connection errors and raw serial traffic.
- Read-only native serial console, copyable status reports and CSV samples.
- Calibration knot export and phase/ADC feedback in native units.
- Offline recovery image preparation from two matching full same-board backups and the verified application manifest.

The recovery tool preserves board-specific reserved bytes and never flashes hardware. Review any diagnostic attachments before sharing, and do not upload full backups or device identity.

## Troubleshooting

If the link remains unknown, verify controller power, completion of startup, common reference ground, TX/RX wiring, compatible signal levels and matching UART settings. Copy the diagnostic report so the exact failed request or reply can be identified. If a shutdown cannot be confirmed, independently remove motor power before disconnecting.

[Project overview](../README.md) | [Firmware guide](../firmware/README.md) | [Bench qualification](../docs/factory-candidate-validation.md)
