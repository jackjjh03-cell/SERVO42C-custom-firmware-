# OpenSERVO42C

> [!WARNING]
> **Experimental firmware. Not qualified for normal motor operation.** The primary candidate uses the reconstructed factory control architecture. Compiled control-loop regression tests have passed, but reliable physical calibration, holding torque, motion and electrical protection have not yet been established. Use stock firmware on working machines. Experimental images can cause unexpected movement, overheating, hardware damage or loss of calibration.

OpenSERVO42C is an unofficial replacement firmware for the MKS SERVO42C closed-loop stepper controller. OpenSERVO42C Studio is the companion desktop application for configuration, monitoring, tuning and diagnostics.

## Supported hardware

The project targets the original SERVO42C with an HC32L130F8UA microcontroller and MT6816 magnetic encoder. Other SERVO42 models and board revisions have not been qualified. Check the markings on your board before programming.

## Primary development candidate

The `hardware-rework` branch uses the pinned, factory-derived R02 implementation for motor control. It retains the original ADC/current regulation, encoder and position control, startup, calibration, OLED menu and reserved flash layout. The companion Studio interface adds the following capabilities:

| Controller | Studio |
| --- | --- |
| OPEN and FOC external Step/Dir; UART motion | Mode selection and explicit enable/disable |
| Native finite UART motion with constant, trapezoidal and S-shaped profiles | Dashboard forward/reverse, angle and native speed |
| Original calibration, settings and protection | Configuration profiles and verified readback |
| Native PID, RAM-only trial gain staging | Bounded automatic response trials and recommendation review |
| Factory stall acknowledgement with PC-session inhibit | Live encoder position, estimated RPM, graph and CSV |
| Original firmware-compatible OLED operation | Full diagnostics and report export |

Travel limits are optional research source and excluded from the primary image. The previous independent MOTOR implementation has additional experimental features (including torque and velocity commands); these are **not** advertised as validated features of the current candidate. Calibration uses the local controller menu. The tuning wizard varies Kp/Kd in a small range and leaves Ki unchanged; it is not a fully general control-rate identifier.

## Downloads

**Download the single `OpenSERVO42C-PRIMARY-<commit>` artifact** from the latest successful factory-core workflow. It contains the correct application HEX, its manifest, the matching Studio source and Windows launch scripts. No older MOTOR or BRINGUP HEX is included. Extract the whole package and read START-HERE.txt first.

Use [Factory-core candidate builds](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) on the `hardware-rework` branch and download the artifact from a successful run. The branch also contains the [published application and matching manifest](firmware/factory-core/).

| File | Purpose |
| --- | --- |
| `FACTORY-CORE-R02-application.hex` | Primary factory-layout experimental firmware |
| `FACTORY-CORE-BUILD.json` | Source revision, checksums, application extent and model qualification |
| `factory_studio.py` and companion Python modules | Matching standalone Studio commissioning interface |
| `control-parity.log` | Compiled control-loop comparison evidence |

The PRIMARY package is the supported test download for this branch. The separate SERVO42C firmware and Studio workflow publishes source-only and explicitly labeled LEGACY-ONLY artifacts for earlier experiments. Do not use those artifacts to flash the primary candidate. The older BRINGUP and MOTOR images use a different flash layout.

## Install Studio

On Windows, install Python with Tcl/Tk support. Python 3.8 is the intended compatibility baseline for Windows 7; Windows 7 itself has not been verified with every current build.

1. Extract the complete source ZIP.
2. Run `setup_studio.cmd` to install the serial dependency.
3. Open `Start Studio.vbs` to launch the application, or use `start_studio.cmd` for startup troubleshooting.
4. Connect a voltage-compatible UART adapter, select the serial port and click **Connect controller** for the factory-derived image. **Bring-up / legacy** uses the old independent firmware protocol.

On Linux or from a terminal in the repository root:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

The primary connection expects factory UART at 115200 baud, address E0, with the extended factory-derived diagnostic interface. The old independent firmware protocol is separate. See the [Studio user guide](studio/README.md).

## Before programming firmware

- Confirm the board works with stock firmware and identify the exact board revision.
- Read and verify two complete factory backups from that controller using an appropriate HC32 programmer. Keep them private and establish a recovery method.
- Do not mass erase. The development HEX images replace the application only and do not contain the complete original device data.
- For diagnostic testing, use an unloaded, secured motor, suitable current-limited power and independent power removal. Do not install on a working machine.
- Before switching from MOTOR/BRINGUP to the factory-core application, restore and verify the complete same-board original stock backup. Their reserved flash regions differ. See the [factory qualification procedure](docs/factory-candidate-validation.md).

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

## Factory-based development direction

See [factory-core implementation and build details](tools/factory_core/README.md), the [published application](firmware/factory-core/) and [factory candidate qualification](docs/factory-candidate-validation.md). The original factory position PID uses Q9, while the previous custom implementation uses Q12; do not copy raw gain values between them. No development candidate is a hardware-qualified release.
