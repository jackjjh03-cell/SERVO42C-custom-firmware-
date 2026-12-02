# OpenSERVO42C

> [!WARNING]
> Experimental development project. The original factory-derived baseline booted and calibrated on the test board; the current firmware and Studio still require physical qualification. Do not install on working machinery.

Replacement firmware and desktop configuration software for the original MKS SERVO42C (HC32L130F8UA, MT6816). The project preserves the native factory motor-control and calibration foundation.

## Download

- [Current application HEX](firmware/r02-development/R02-application.hex)
- [Build information and checksums](firmware/r02-development/R02-BUILD.json)
- [Matched firmware and Studio builds](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)

Use the HEX and Studio from the same successful build. The HEX replaces the application only. Verify two complete same-board backups first; **do not mass erase**. If the board previously ran the independent MOTOR/BRINGUP firmware, restore the original same-board stock backup before applying the current application.

## Studio

Extract the project or matched package. On Windows, install Python with Tcl/Tk (Python 3.8 is the intended Windows 7 baseline), run `setup_studio.cmd` once, then open `Start Studio.vbs`. Use `start_studio.cmd` for troubleshooting.

Connect a compatible UART adapter, select the COM port and use **Connect controller**. Default baud/address: 115200 / E0; use UART settings to match the controller. Initial calibration is performed on the controller if required.

| Mode | Motion source | Studio |
|---|---|---|
| OPEN | External STEP/DIR | Monitor and configure |
| FOC | Closed-loop external STEP/DIR | Monitor and configure |
| UART | Serial commands | Position, velocity, timed jog, experimental raw torque |

System, OPEN, FOC and UART settings tabs separate global settings from PC-stored mode profiles. Studio restores a saved mode profile during explicit, inhibited mode changes; the controller still has shared onboard settings. No motion or configuration write on connect.

## Project layout

- [Firmware](firmware/README.md): current application and build manifest.
- [Studio](studio/README.md): desktop application, setup, profiles, calibration and diagnostics.
- [Factory source and build tools](tools/factory_core/README.md): pinned upstream, integration patches and compiled verification.
- [Bench Tester](tools/SERVO42C_Bench_Tester/): optional Arduino Uno signal generator and logging application.
- [Hardware reference](docs/hardware.md), [bench qualification](docs/factory-candidate-validation.md), [scope guide](docs/bringup-scope.md).

The `main` branch is now the only active development and publication branch. The previous hardware-rework project was merged into main, retaining both histories. The [pre-consolidation commit](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/229472629d0000b08b6689df932932479263b9b4) retains obsolete MOTOR/BRINGUP sources, firmware and historical audits. The [calibrated baseline](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/41fb67ea5d99c4db4c120f606cdfae265eb1f674/firmware/factory-core/FACTORY-CORE-R02-application.hex) remains pinned separately for recovery. Neither historical snapshot is a current update.

## Development

Every application build uses the pinned [factory reconstruction](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation), compiled regression, stock-control parity, application bounds, and Linux/Windows Studio tests. See [integration status](docs/r02-integration-status.md). Report problems with a Studio diagnostic export and build information; never post full board backups or device identity.

Project-authored code is distributed under the [MIT license](LICENSE). See [NOTICE](NOTICE.md). This project is not affiliated with Makerbase.
