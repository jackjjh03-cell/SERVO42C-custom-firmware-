# OpenSERVO42C

OpenSERVO42C is custom firmware and a desktop application for the MKS SERVO42C closed-loop stepper motor driver. It builds on the original factory firmware and adds PC-based motor control, configuration, tuning and monitoring without replacing the factory encoder calibration or motor-control algorithms.

## Features

- OPEN, FOC and UART operating modes.
- External STEP/DIR control with UART configuration and monitoring in OPEN and FOC.
- Incremental and absolute positioning, hold-to-jog and continuous rotation in UART mode.
- Constant-speed, trapezoidal and S-curve motion profiles with independent acceleration and deceleration.
- PC-based motion planning and reusable motion presets.
- Separate motor settings and named profiles for OPEN, FOC and UART.
- Quick and thorough automatic PID tuning with response comparisons and manual gain adjustment.
- Onboard and PC-controlled encoder calibration.
- Live graph overview, resizable graph windows, adjustable scaling, electrical feedback, CSV export and diagnostic reports.
- Offline firmware backup verification and recovery tools in Studio's Advanced tools menu.

## Hardware

The firmware is designed for the original SERVO42C with the HC32L130F8UA microcontroller and MT6816 magnetic encoder. Check the hardware revision before programming. Other SERVO models and controller revisions are not interchangeable.

## Downloads

| File | Description |
| --- | --- |
| [Firmware HEX](firmware/r02-development/R02-application.hex) | Application image for the controller |
| [Build information](firmware/r02-development/R02-BUILD.json) | Source revision, SHA-256 checksums and memory usage |
| [Firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) | Matching firmware, Studio and build files |

Open the latest successful workflow and download its matched development package from the Artifacts section. GitHub may require you to sign in to download an artifact.

## Getting started

1. Make two matching full flash backups of your controller before programming.
2. Follow the [firmware programming guide](firmware/README.md) to install the application HEX without erasing the original identity, settings or calibration.
3. If initial calibration is required, use the controller's onboard Calibrate menu.
4. On Windows, install Python with Tcl/Tk support, run `setup_studio.cmd`, then open `Start Studio.vbs`. Use Python 3.8 on Windows 7.
5. Connect a compatible USB-to-UART adapter and select its COM port in Studio. Match the controller's baud rate and address (normally 115200 and E0).
6. Click **Connect controller**. Select UART for direct motor movement from Studio, or keep OPEN/FOC for external STEP/DIR control.

The serial port is selected manually each time Studio starts. Firmware programming and recovery are separate from the normal workspace; open **Advanced tools** while disconnected to access those utilities.

Start with an unloaded, secured motor and an independent means of cutting motor power. Connecting Studio does not enable the motor.

## Documentation

- [OpenSERVO42C Studio user guide](studio/README.md)
- [Firmware installation and flash layout](firmware/README.md)
- [Source and build instructions](tools/factory_core/README.md)
- [Hardware reference](docs/hardware.md)
- [Motor commissioning checklist](docs/factory-candidate-validation.md)

## Development and support

GitHub Actions builds the firmware, checks the retained factory routines, runs firmware regression tests and runs Studio tests on Linux and Windows. The repository publishes the application HEX and its build manifest after these checks pass.

For bugs or feature requests, open an [issue](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues). Include the firmware build revision, controller revision, steps to reproduce the problem and a report from Studio if available. Keep full controller backups private.

## License

Released under the [MIT License](LICENSE). The project uses the [OpenSERVO42C factory firmware reconstruction](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation); see [NOTICE](NOTICE.md) for attribution. OpenSERVO42C is an independent project and is not affiliated with Makerbase.
