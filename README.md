# OpenSERVO42C

> [!WARNING]
> Experimental firmware; physical validation is incomplete. Use stock firmware on working machinery.

> [!IMPORTANT]
> **Development foundation: pinned R02.** The controller successfully booted and calibrated with the factory-derived R02 candidate. Its exact image is [pinned here](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/41fb67ea5d99c4db4c120f606cdfae265eb1f674/firmware/factory-core/FACTORY-CORE-R02-application.hex), SHA-256 `91ae9970a67820764909e11d063db1ef0b079f250103ef67c78f777991425086`. The independent MOTOR runtime failed physical testing and is no longer the development foundation. Do not flash its images for this integration. The full Studio code and MOTOR feature implementations remain available for incremental migration.

OpenSERVO42C is an unofficial replacement firmware for the MKS SERVO42C closed-loop stepper controller. OpenSERVO42C Studio is the companion desktop application for configuration, monitoring, tuning and diagnostics.

## Supported hardware

The project targets the original SERVO42C with an HC32L130F8UA microcontroller and MT6816 magnetic encoder. Other SERVO42 models and board revisions have not been qualified. Check the markings on your board before programming.

## Primary development candidate

R02 factory-derived initialization, current regulation, position control, encoder handling, calibration, flash layout and interrupt paths are the foundation. The calibrated baseline is frozen at commit `41fb67ea5d99c4db4c120f606cdfae265eb1f674` (branch `r02-calibrated-baseline`). New functions are ported individually onto this foundation, with compiled control parity and regression tests. The independent MOTOR source and Studio UI remain available as a feature reference, not as the runtime foundation.

## Downloads

[Exact R02 application that calibrated](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/41fb67ea5d99c4db4c120f606cdfae265eb1f674/firmware/factory-core/FACTORY-CORE-R02-application.hex). Restore a verified same-board backup containing the successful calibration before switching back from the independent MOTOR layout. Do not mass erase. The baseline is not a complete flash image.

The matching R02 firmware and Studio development package is assembled only after compiled regression, Linux UI and Windows Python 3.8 tests pass. [R02 integration builds](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml). Native dashboard, settings, finite motion profiles, leased velocity/jog, calibration progress and LUT readback, PID trials, OLED and diagnostics are integrated; torque is experimental bounded raw demand. No travel limits. Physical validation remains required; do not use older independent MOTOR images.

## Install Studio

On Windows, install Python with Tcl/Tk support. Python 3.8 is the intended compatibility baseline for Windows 7; Windows 7 itself has not been verified with every current build.

1. Extract the complete source ZIP.
2. Run `setup_studio.cmd` to install the serial dependency.
3. Open `Start Studio.vbs` to launch the application, or use `start_studio.cmd` for startup troubleshooting.
4. Connect a voltage-compatible UART adapter, select the serial port and use the native R02 connection. The independent MOTOR connection remains for archived experiments.

On Linux or from a terminal in the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

R02 uses its native UART protocol, typically 115200 baud, E0. The independent MOTOR protocol is incompatible. See the [Studio user guide](studio/README.md).

## Before programming firmware

- Confirm the board works with stock firmware and identify the exact board revision.
- Read and verify two complete factory backups from that controller using an appropriate HC32 programmer. Keep them private and establish a recovery method.
- Do not mass erase. The development HEX images replace the application only and do not contain the complete original device data.
- For diagnostic testing, use an unloaded, secured motor, suitable current-limited power and independent power removal. Do not install on a working machine.
- Before switching from factory-core to MOTOR, retain a complete same-board backup of the currently calibrated image. Studio's offline recovery image builder can preserve verified calibration and generate native settings without another energized sweep. Before switching from MOTOR/BRINGUP to the factory-core application, restore and verify the complete same-board original stock backup. Their reserved flash regions differ. See the [factory qualification procedure](docs/factory-candidate-validation.md).

See the [firmware guide](firmware/README.md), [backup and qualification procedure](docs/hardware-rework.md) and [scope testing guide](docs/bringup-scope.md). Studio does not program the firmware itself.

## Diagnostics and support

In Studio, open **Diagnostics → Testing & issue guide** for expected readings, measurement points and instructions for collecting a report. Save a text report and, if useful, a BRINGUP CSV capture.

If the controller behaves unexpectedly, check [GitHub Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues) for an existing report. Include the build commit, board revision, motor and supply details, steps to reproduce, expected and actual behavior, and relevant diagnostic files. Review attachments before posting; do not upload factory backups or device identity.

## Bench testing utility

The [SERVO42C Bench Tester](tools/SERVO42C_Bench_Tester/) is a standalone Arduino Uno/CNC Shield pulse generator and PC application for comparing stock firmware with BRINGUP. It includes guided tests, session logging and ZIP export for diagnostic reports and scope photographs. Read its wiring and safety instructions before connecting a controller.

## Documentation

- [Firmware, operating modes and building](firmware/README.md)
- [Studio installation and controls](studio/README.md)
- [Hardware reference](docs/hardware.md) and [scope testing](docs/bringup-scope.md)
- [Encoder and calibration](docs/encoder.md)
- [Motion and PID](docs/motion-and-pid.md)
- [Serial protocol](docs/protocol.md)
- [Memory and timing](docs/memory-and-timing.md)
- [Development test procedure](docs/bench-validation.md) and [known electrical issue](docs/energized-feedback-audit.md)

## Source and license

`firmware/` contains the embedded source; `studio/` contains the desktop application; `tools/` and `tests/` contain build and test utilities.

Project-authored code and documentation are available under the [MIT license](LICENSE). This project is not affiliated with Makerbase. Factory firmware research is maintained separately in the [firmware reconstruction repository](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation); see [NOTICE](NOTICE.md).

## Factory control foundation

See [factory-core implementation and build details](tools/factory_core/README.md), the [published application](firmware/factory-core/) and [factory candidate qualification](docs/factory-candidate-validation.md). The original factory position PID uses Q9, while MOTOR uses Q12; do not copy raw gain values between them. No development candidate is a hardware-qualified release.
