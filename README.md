# OpenSERVO42C

> [!WARNING]
> **Experimental firmware. Not qualified for normal motor operation.** MOTOR is the full-feature development candidate. The factory-derived hardware reference has calibrated on a test controller, but MOTOR electrical operation is not yet qualified. Use stock firmware on working machines. Experimental images can cause unexpected movement, overheating, hardware damage or loss of calibration.

OpenSERVO42C is an unofficial replacement firmware for the MKS SERVO42C closed-loop stepper controller. OpenSERVO42C Studio is the companion desktop application for configuration, monitoring, tuning and diagnostics.

## Supported hardware

The project targets the original SERVO42C with an HC32L130F8UA microcontroller and MT6816 magnetic encoder. Other SERVO42 models and board revisions have not been qualified. Check the markings on your board before programming.

## Primary development candidate

MOTOR is the independent, full-feature OpenSERVO42C controller. Studio is the primary configuration, motion, calibration, tuning and diagnostic interface. Existing FOC, OPEN and UART modes, motion profiles, travel limits, PID tuning, telemetry, configuration profiles and OLED functions remain in the project. Hardware qualification is still required.

The factory-derived R02 build is retained separately as a hardware reference and recovery comparison, not a substitute for MOTOR or full Studio.

## Downloads

Download the matching `OpenSERVO42C-MOTOR-Studio-<commit>` package from a successful [MOTOR and Studio workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/open-firmware.yml) on hardware-rework. It includes exactly one application HEX, `firmware/MOTOR-development.hex`, checksums, Studio and launch scripts. BRINGUP is a separate diagnostic image in the MOTOR-and-BRINGUP-images artifact.

The [factory-core image](firmware/factory-core/) uses a different flash layout and protocol. It is a reference build only.

## Install Studio

On Windows, install Python with Tcl/Tk support. Python 3.8 is the intended compatibility baseline for Windows 7; Windows 7 itself has not been verified with every current build.

1. Extract the complete source ZIP.
2. Run `setup_studio.cmd` to install the serial dependency.
3. Open `Start Studio.vbs` to launch the application, or use `start_studio.cmd` for startup troubleshooting.
4. Connect a voltage-compatible UART adapter, select the serial port and click **Connect controller** for MOTOR or BRINGUP. **Factory reference** is for the separate factory-derived image.

On Linux or from a terminal in the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

The primary connection uses the independent MOTOR/BRINGUP protocol at 115200 baud. The factory reference connection uses the separate factory protocol. See the [Studio user guide](studio/README.md).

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

## Factory hardware reference

See [factory-core implementation and build details](tools/factory_core/README.md), the [published application](firmware/factory-core/) and [factory candidate qualification](docs/factory-candidate-validation.md). The original factory position PID uses Q9, while MOTOR uses Q12; do not copy raw gain values between them. No development candidate is a hardware-qualified release.
