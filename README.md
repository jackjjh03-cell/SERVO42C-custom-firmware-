# OpenSERVO42C

Custom firmware and desktop software for the MKS SERVO42C closed-loop stepper driver. OpenSERVO42C extends the original firmware with PC-based configuration, motion control, tuning and monitoring while retaining its factory control and encoder calibration routines.

## Downloads and quick start

| Download / guide | What you need |
| --- | --- |
| **[Firmware HEX](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/raw/refs/heads/main/firmware/OpenSERVO42C-application.hex)** | Application image for UART ISP programming |
| **[Firmware + Studio package](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)** | Matching firmware, Python application and user guides. Open the latest successful run and download its OpenSERVO42C-matched artifact. |
| [Firmware installation](firmware/README.md) | BOOT0, compatible hardware, flash layout and backup precautions |
| [Studio user guide](studio/README.md) | Setup, controls, configuration, calibration and tuning |
| [Commissioning checklist](docs/factory-candidate-validation.md) | Ordered checks for the first bench test |
| [Build information](firmware/BUILD.json) | Exact source revision, checksums and memory use |

The matching package is a Python source distribution, not an installer. Extract it before launching Studio; on Windows install Python with Tcl/Tk support, run `setup_studio.cmd`, then open `Start Studio.vbs`. Windows 7 requires Python 3.8. Linux instructions are in the Studio guide. GitHub may require sign-in to download workflow artifacts. The package includes a SHA-256 inventory.

## OpenSERVO42C Studio

![OpenSERVO42C Studio dashboard with motor controls, live encoder feedback and position graph](docs/assets/studio-dashboard.png)

*Actual Studio dashboard with simulated telemetry and an example position trace, not a physical hardware test.*

## Features

- OPEN, FOC and UART modes, with UART monitoring and configuration in all three.
- External STEP/DIR, incremental and absolute moves, hold-to-jog, continuous rotation and independent acceleration/deceleration profiles.
- PC-based motion planning, reusable motion presets and named motor-configuration profiles.
- Automatic and manual PID tuning, response graphs and performance tests.
- Encoder calibration, same-assembly calibration archive backup and restoration, shared zero and live encoder readback.
- Confirmed stationary EN Hold on disconnect; separate Stop motion and Disable output controls.
- Grouped UART telemetry, live graphs, CSV export, fault information and diagnostic reports.

## Hardware and setup

The firmware targets the original SERVO42C with the HC32L130F8UA MCU and MT6816 magnetic encoder. Check the controller revision before programming; other models and revisions are not interchangeable. See the [hardware reference](docs/hardware.md).

1. Preserve a full same-board backup and program only the application region using the UART ISP bootloader.
2. Complete the onboard encoder calibration if necessary.
3. Connect a 3.3 V logic USB-to-UART adapter with common ground and crossed TX/RX.
4. Open Studio and select the serial port, baud rate and address (normally 115200 and E0). Click **Connect controller**; connection is read-only.
5. Use the commissioning checklist with a secured, unloaded motor, appropriate current-limited supply and independent hardware power cutoff.

The firmware is experimental. Automated build and model verification do not replace physical controller testing.

## Repository layout

| Folder | Contents |
| --- | --- |
| [firmware](firmware/) | Ready-to-flash HEX, build manifest and installation guide |
| [studio](studio/) | Desktop application and its user guide |
| [docs](docs/) | Hardware reference, commissioning procedure and dashboard preview |
| [tools](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/main/tools) | Studio runtime support and backup inspection |
| [development](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/main/development) | Build scripts, regression tests and internal implementation notes |

## Development and support

The [developer guide](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/main/development) and [build instructions](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/main/development/firmware/README.md) describe the pinned original source and verification workflow. Generated C source, linker map and detailed test logs are available in the separate factory-core artifact of successful builds. The main user package contains only runtime files, firmware and user documentation.

Report bugs or request features in [Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues). Include the firmware build revision, controller revision, reproduction steps and a Studio diagnostic report if available. Keep full controller backups private.

## License

Released under the [MIT License](LICENSE). The project uses the [OpenSERVO42C factory firmware reconstruction](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation); see [NOTICE](NOTICE.md) for attribution. OpenSERVO42C is independent and is not affiliated with Makerbase.
