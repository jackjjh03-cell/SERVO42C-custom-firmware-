# OpenSERVO42C

> [!WARNING]
> This project is experimental and still under development. Automated testing has passed, but the current firmware and Studio have not completed physical motor testing. Do not use this firmware on working machinery.

OpenSERVO42C is custom firmware for the original MKS SERVO42C closed-loop stepper controller, with a desktop application for configuration, motor control, tuning and diagnostics. It builds on the original factory motor-control and encoder calibration routines.

## Features

- OPEN and FOC operation through external STEP/DIR inputs.
- UART monitoring and configuration in all three operating modes.
- UART position moves, continuous velocity, timed jog and experimental raw torque control.
- Independent PC-stored settings profiles for OPEN, FOC and UART.
- Constant-speed, trapezoidal and S-shaped finite movement profiles.
- Original-style OLED menu, onboard calibration and configurable UART baud/address.
- Studio calibration, PID tuning trials, live graphs, CSV export and serial diagnostics.

## Downloads

| File | Description |
|---|---|
| [Firmware HEX](firmware/r02-development/R02-application.hex) | Current controller application |
| [Build information](firmware/r02-development/R02-BUILD.json) | Firmware checksum and source revision |
| [Firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) | Matching packages from successful builds |

Download a complete matching package from GitHub Actions. There is one active firmware and one Studio application, maintained on `main`.

## Getting started

**Controller:** Confirm that the board uses the HC32L130F8UA and MT6816. Make two matching full flash backups from the same board before programming. The development HEX contains the application only; do not mass erase or overwrite the reserved calibration and settings region.

**Studio:** Install Python with Tcl/Tk, extract the project, run `setup_studio.cmd` and open `Start Studio.vbs`. Select the UART adapter's COM port, match the controller's baud rate and address (normally 115200 / E0), and click **Connect controller**.

| Mode | Motor control | Studio access |
|---|---|---|
| OPEN | External STEP/DIR, open loop | Monitoring and settings |
| FOC | External STEP/DIR, closed loop | Monitoring and settings |
| UART | Serial movement commands | Monitoring, settings and direct movement |

Studio does not enable or write to the controller automatically on connection. Its settings tabs separate system settings from the individual mode profiles. Profiles are stored on the PC and restored during explicit mode changes through Studio, while the motor is inhibited.

## Documentation

| Guide | Contents |
|---|---|
| [Firmware](firmware/README.md) | Programming, operating modes, memory layout and recovery |
| [Studio](studio/README.md) | Installation, dashboard, mode profiles, tuning and diagnostics |
| [Build tools](tools/factory_core/README.md) | Source generation, protocol and verification |
| [Bench Tester](tools/SERVO42C_Bench_Tester/README.md) | Arduino Uno STEP/DIR/EN signal generation and test logging |
| [Hardware reference](docs/hardware.md) | Hardware details and measurement precautions |
| [Bench qualification](docs/factory-candidate-validation.md) | Physical test procedure |

## Development and support

The firmware is built from a pinned factory reconstruction with project-specific integration changes. Automated verification checks the compiled motor-control behavior, application size, reserved flash boundaries and Studio on Linux and Windows. [View build results](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/runs/46878100883).

Report unexpected behavior through [GitHub Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues), including the build information, hardware setup and Studio diagnostic report. Keep full controller backups and device identity private.

Project-authored code is available under the [MIT license](LICENSE). See [NOTICE](NOTICE.md) for the factory reconstruction attribution. This project is not affiliated with Makerbase.
