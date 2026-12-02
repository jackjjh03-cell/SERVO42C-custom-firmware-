# OpenSERVO42C Studio

The current Studio works with the native factory-derived development firmware. It is a dark desktop application, with Python 3.8 compatibility intended for Windows 7 and support for newer Windows and Linux Python environments.

## Start

Extract the [matched package](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml). Install Python/Tcl-Tk and run `setup_studio.cmd`, then `Start Studio.vbs`. If startup fails use `start_studio.cmd`; the windowed launcher records startup errors. From the repository root on Linux:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

Select the COM port and use **Connect controller**. Set matching baud and address in **UART settings**. The controller's normal menu provides UartBaud and UartAddr. A zero saved baud becomes 115200 after normal startup. Initial calibration may be required before UART becomes available. The program does not require an exact firmware revision to connect; actual capability and control-state readbacks determine which operations can be used. Unknown control state remains read-only.

## Dashboard

OPEN and FOC retain external STEP/DIR. UART communications provide monitoring and configuration in every normal mode. Select OPEN, FOC or UART and apply while output is disabled. UART mode separately exposes Position, Velocity, Jog and experimental raw torque. Direction buttons perform the selected movement. Position supports finite full-step increments and session-relative absolute targets; Hold stops by Disable on release. Velocity is leased and requires renewals; timed jog and torque use a bounded duration in native ticks. Speed is native pulses/tick, not a calibrated RPM command. Stop/Disable remains accessible.

## Settings

Motor setup has System, OPEN, FOC and UART tabs. System contains shared microsteps, enable polarity, direction, protection and interpolation. Each mode profile holds current index, raw Kp/Ki/Kd, current-loop gain and PWM limit. Factory PID gains use Q9. Capture active settings, save a PC profile, and apply it to the selected mode with output inhibited. The outgoing mode is captured if no profile exists; saved target settings are restored on an explicit Studio mode switch. The controller has one shared persistent record: local menu mode changes do not apply PC-stored profiles. Verify the connected motor before using a saved profile. No automatic profile write on connect.

## Calibration, tuning and diagnostics

Calibration uses the original factory sweep. Initial calibration is local; a subsequent sweep can be requested through Studio while inhibited, with independent cutoff available. Read and export only the verified committed knots. Bounded PID trials require a calibrated, inhibited UART configuration and a secured unloaded motor. Temporary gains are not automatically saved. The response trace uses host-rate samples. Diagnostics includes raw native readbacks, copy/save report and a read-only serial console. Do not treat model or serial readback as a physical safety certification.

The offline recovery action requires two matching full independent reads of the same board and a verified application/manifest; it preserves the reserved region and never programs hardware. Keep backups private.

See [firmware guide](../firmware/README.md) and [bench qualification](../docs/factory-candidate-validation.md). Obsolete MOTOR/BRINGUP interfaces are not offered as a connection option; shared older UI modules remain temporarily because the current native workspace depends on them. Historical source is in the [archive](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/229472629d0000b08b6689df932932479263b9b4).
