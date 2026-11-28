# SERVO42C Custom Firmware

Custom firmware for the MKS SERVO42C with closed-loop motion control, configurable protection, encoder calibration and a PC application for setup, monitoring and PID tuning.

![Build](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/open-firmware.yml/badge.svg?branch=main)

The project targets the original MKS SERVO42C controller equipped with the HC32L130F8UA microcontroller. It includes a complete independent firmware source tree and OpenSERVO42C Studio, a desktop application for configuring the controller over UART.

The firmware provides standalone motor control and external Step/Dir operation, with access to the settings and feedback needed to tune the motor for a particular mechanism. Step/Dir operation requires a separate device to generate the command pulses.

## Firmware

| Control mode | Purpose |
| --- | --- |
| Closed-loop Step/Dir | Follow command pulses from an external controller using encoder feedback. |
| Position | Move to an absolute position using the internal motion planner. |
| Velocity | Run at a commanded signed speed. |
| Jog | Move at a commanded rate for a limited command duration. |
| Torque | Apply a signed current demand for a limited command duration. |
| Open loop | External Step/Dir operation without closed-loop position correction. |

The interface currently labels closed-loop Step/Dir mode as `CNC`. This is only an operating-mode label, not a standalone machine controller or G-code interpreter.

Other features include:

- Encoder-based position feedback and phase-current control.
- Adjustable PID gains, deadband and output limit.
- Trapezoidal and quintic S-curve motion profiles with configurable speed, acceleration, deceleration and jerk.
- Configurable microstepping, motor geometry, direction and enable-input polarity.
- Software travel limits with manual endpoint teaching.
- Following-error, stall, encoder, electrical, travel and timing fault handling.
- Monitor, warn and protect policies for configurable noncritical protection.
- Onboard settings storage, encoder correction table support and OLED status/setup menus.

See the [firmware README](firmware/README.md) for operating modes, protection, hardware details and build information.

## OpenSERVO42C Studio

Studio is the companion PC application. It provides a dark-themed graphical interface for setting up the controller, controlling motion, examining feedback and tuning the motor without having to enter raw serial commands.

| Monitor & motion | Configuration & tuning |
| --- | --- |
| Live actual and target position | Read and edit controller settings |
| Position, error, speed and load graphs | Save settings to controller flash |
| Counts, degrees, revolutions, mm and inches | Import and export JSON profiles |
| Position, velocity, jog and torque commands | Recorded PID trials and gain suggestions |
| Manual travel-limit teaching | Encoder calibration and LUT programming |
| Fault and hardware diagnostics | CSV export of telemetry and recorded traces |

**Travel-limit teaching:** disable the motor, move the shaft or mechanism by hand to each endpoint, capture the encoder positions, set inward margins and apply the limits. The encoder remains available while motor output is disabled.

**PID tuning:** record a controlled position move and compare the measured following error, overshoot, settling time and demand with other gain settings. Studio can suggest additional gain combinations within user-defined bounds.

Read the [Studio README](studio/README.md) for the interface overview, installation and operating instructions.

## Getting started

### PC software

Install Python with Tcl/Tk support. On Windows, Python 3.8 is the intended baseline for older systems.

1. Download or clone this repository and extract it to a folder.
2. Run `setup_studio.cmd` once to install the serial dependency.
3. Double-click `start_studio.cmd` to open Studio.
4. Select the controller's serial port and connect.

Linux and other Python environments can start Studio from the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

Studio communicates with this project's firmware using its own UART protocol at 115200 baud. It is not a configuration utility for the stock Makerbase firmware.

### Firmware builds

The firmware is written in C with a small ARM assembly runtime. GitHub Actions builds the host tools, runs the regression suite, checks the Cortex-M0+ application layout and publishes application HEX files.

Open the [Actions tab](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions), select a successful run and download the application images or source snapshot from its artifacts.

| Image | Contents |
| --- | --- |
| `MOTOR-development.hex` | Motor controller application, including the control modes and configuration protocol. |
| `BRINGUP-development.hex` | Hardware acquisition and diagnostic application with motor output inhibited. |

For local build commands, toolchain requirements and flash layout, see the [firmware README](firmware/README.md).

**Programming:** use an external programmer appropriate for the HC32L130. These are application-only images, not full device backups. Keep a complete backup of the controller's original flash, preserve its identity and calibration pages, and do not use mass erase with an application-only HEX. Studio does not flash the firmware itself.

## Repository layout

```text
firmware/       Embedded controller source, HAL and target runtime
studio/         Desktop application and serial client
tests/          C and Python regression tests
tools/          ARM build checks and Intel HEX export
docs/           Technical notes and hardware references
.github/        GitHub Actions build workflows
CMakeLists.txt  Native build and test definitions
```

## Technical documentation

- [Hardware reference](docs/hardware.md)
- [Encoder and calibration reference](docs/encoder.md)
- [Motion and PID design notes](docs/motion-and-pid.md)
- [UART protocol reference and history](docs/protocol.md)
- [Memory and timing design notes](docs/memory-and-timing.md)
- [Commissioning procedure](docs/bench-validation.md)

The design notes record earlier implementation decisions; the firmware and Studio READMEs describe the current source.

## License and project background

Project-authored source and documentation are available under the [MIT license](LICENSE). This is an unofficial project and is not affiliated with Makerbase.

Hardware research and earlier development history are retained in the separate [SERVO42C firmware reconstruction repository](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation). The reconstructed factory firmware is not part of this repository. See the [source notice](NOTICE.md).
