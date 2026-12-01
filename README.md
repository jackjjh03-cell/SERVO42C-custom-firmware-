# OpenSERVO42C

> [!WARNING]
> **Experimental firmware. Not ready for normal motor operation.** Current-feedback faults during energized calibration remain unresolved. Use the original Makerbase firmware on working machines. Development builds may cause unexpected movement, overheating, hardware damage or loss of calibration data.

OpenSERVO42C is an unofficial replacement firmware for the MKS SERVO42C closed-loop stepper controller. OpenSERVO42C Studio is the companion desktop application for configuration, monitoring, tuning and diagnostics.

## Supported hardware

The project targets the original SERVO42C with an HC32L130F8UA microcontroller and MT6816 magnetic encoder. Other SERVO42 models and board revisions have not been qualified. Check the markings on your board before programming.

## Features

| Firmware | Studio |
| --- | --- |
| FOC and open-loop Step/Dir control | Live position, RPM, error and load |
| UART position, velocity, jog and torque modes | Mode selection and configuration profiles |
| Adjustable PID and motion limits | Graphs, response traces and PID trials |
| Encoder feedback and calibration | Guided calibration and travel-limit setup |
| Configurable protection and saved settings | Hardware diagnostics and report export |

These are implemented development features, not a claim that every mode works on physical hardware. UART, raw encoder feedback and idle ADC acquisition have been exercised on a controller. Reliable energized calibration, motion and electrical protection still require hardware testing.

## Downloads

Open [GitHub Actions](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/open-firmware.yml), select the intended branch and a successful **SERVO42C firmware and Studio** run, and download the artifacts at the bottom of the run.

| File | Purpose |
| --- | --- |
| `BRINGUP-development.hex` | Diagnostic firmware. Motor output is intentionally inhibited. |
| `MOTOR-development.hex` | Experimental motor-control firmware. Not approved for energized testing or normal use. |
| `README.txt` and `SHA256SUMS.txt` | Build commit, warnings and file checksums. |
| Source ZIP | Matching firmware source and Studio application. |

Use the source ZIP and firmware images from the same build. GitHub Actions artifacts are development downloads, not stable releases. Successful builds on main and hardware-rework also publish verified HEX files, checksums and BUILD-INFO.txt to their own branch. Publication follows the tests; while a new build is pending, the tracked images may still be older. Check BUILD-INFO.txt against the successful source commit or use the exact run's artifacts. The published images are experimental, not hardware-qualified.

## Install Studio

On Windows, install Python with Tcl/Tk support. Python 3.8 is the intended compatibility baseline for Windows 7; Windows 7 itself has not been verified with every current build.

1. Extract the complete source ZIP.
2. Run `setup_studio.cmd` to install the serial dependency.
3. Open `Start Studio.vbs` to launch the application, or use `start_studio.cmd` for startup troubleshooting.
4. Connect a voltage-compatible UART adapter, select the serial port and click **Connect / reconnect**.

On Linux or from a terminal in the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

Studio uses 115200 baud and the OpenSERVO42C serial protocol. It is not a configuration utility for stock Makerbase firmware. See the [Studio user guide](studio/README.md).

## Before programming firmware

- Confirm the board works with stock firmware and identify the exact board revision.
- Read and verify two complete factory backups from that controller using an appropriate HC32 programmer. Keep them private and establish a recovery method.
- Do not mass erase. The development HEX images replace the application only and do not contain the complete original device data.
- For diagnostic testing, use an unloaded, secured motor, suitable current-limited power and independent power removal. Do not install on a working machine.
- Start with BRINGUP. Studio recognizes it and opens Diagnostics automatically.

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

## Factory-based development direction (hardware-rework)

The [factory-core recovery baseline](tools/factory_core/README.md) is the motor-control foundation for the next development iteration. It retains the pinned R02 factory-derived motor, startup, calibration, timing and persistence implementation; only the Studio interface is extended. The normal Studio connection bar provides an explicit Factory core protocol choice. The existing independently implemented MOTOR/BRINGUP source and images remain available as experimental comparison and diagnostic builds, not the preferred basis for further motor-control changes.

The [factory-core application directory](firmware/factory-core/) has a different flash layout from the custom MOTOR. Restore a verified same-board stock backup before changing layouts. The original factory PID uses Q9, while the previous custom implementation uses Q12. Do not copy raw values between them. Neither candidate is a hardware-qualified release. The factory-based application must be verified to calibrate, save, hold and move safely before additional controller-side motion features are released.
