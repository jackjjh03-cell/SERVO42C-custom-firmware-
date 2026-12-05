# OpenSERVO42C firmware

The firmware is intended for the original MKS SERVO42C with an HC32L130F8UA microcontroller and MT6816 magnetic encoder. It retains the factory position and current control loops, encoder calibration, nonvolatile settings and flash layout. Additional commands allow Studio to configure the controller, plan movements, tune gains and monitor its operation.

## Downloads

- [Application HEX](OpenSERVO42C-application.hex)
- [Build manifest and checksums](BUILD.json)
- [Matching firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)

Use the firmware and Studio from the same successful build. The manifest identifies the exact source revision, image checksums and memory usage.

## UART bootloader (BOOT0)

On the HC32L130F8UA (QFN32), **BOOT0 (PD03) is MCU pin 31**. Pull BOOT0 to the board's 3.3 V logic supply during reset or power-up to enter UART ISP mode. Release the pull-up and reset with BOOT0 low to run the installed firmware.

Use a 3.3 V logic USB-to-UART adapter, with motor power disconnected. If accessing BOOT0 through a nearby resistor or test point, verify continuity to pin 31 on your board revision before applying voltage.

Keep a full same-board flash backup. Program the application region only; do not mass erase the chip or overwrite the reserved regions listed below.

Reference: [HC32L13x datasheet, pages 28 and 37](https://unirec.ru/upload/datasheets/DS_HC32L13xSeriesDatasheet_Rev2.1.pdf).

## Operating modes

| Mode | Motor control |
| --- | --- |
| OPEN | Open-loop external STEP/DIR |
| FOC | Closed-loop external STEP/DIR with encoder feedback |
| UART | Serial position, jog, continuous velocity and bounded raw torque commands |

UART communication remains available for configuration and monitoring in all three modes. The OLED provides local mode selection, calibration, UART baud/address and enable settings. Perform initial calibration onboard. The recovery firmware offers read-only UART diagnostics while startup is waiting for calibration or fault recovery.

Supported baud rates: 9600, 19200, 25000, 38400, 57600 and 115200. Addresses range from E0 to E9. A stored baud value of zero defaults to 115200. The local UartBaud Disable selection turns communication off for the current session without changing the stored baud rate or releasing stationary motor hold. Select a baud rate to resume communication. Local UART disable is blocked during commanded UART motion.

## Motor control and motion profiles

UART position movements use the factory motor-control path with constant-speed, trapezoidal or S-curve pulse scheduling. Acceleration and deceleration can be configured independently with the matching Studio package.

In all three operating modes, EN L means active low, EN H means active high, and EN Hold ignores the external pin. In UART the software enable request must also be armed. Entering UART locally arms it unless software inhibit or a fault prevents output. Studio arms it after verifying its mode/profile transition. Physical EN deassertion stops UART movement. Reassertion establishes a fresh stationary hold at the current position. An interrupted leased movement retains its protective inhibit. A cold restart clears saved motion, and returning to the origin requires an explicit request with output enabled. Calibration is a separate explicit service operation.

A normal stop of Studio-controlled incremental, absolute, velocity or hold-to-jog movement stops pulse progression and leaves the position loop active. Disable, experimental torque shutdown, lease expiration and protective faults use the output shutdown path instead. Studio verifies the resulting controller state before admitting another movement. With EN configured as Hold, Studio can leave a verified stationary UART motor energized when disconnecting or closing. Active movement and explicit Disable retain their separate shutdown paths.

The controller stores one native settings record; separate mode profiles are managed by Studio on the PC. Position-loop gains use the factory Q9 format. Current-loop gain, PWM limit and OPEN Ma are separate settings. Electrical feedback and raw torque demand are not calibrated amperes or N·m. Software travel limits are not enabled.

## Position reference and encoder feedback

The OLED and Studio share a volatile position reference, initialized after valid startup feedback and successful calibration. The manual zero command changes only the display reference. Pd and Ed indicate position and following error in degrees. The display-reference offset uses signed 32-bit encoder counts (approximately ±32,768 revolutions); native multi-turn readback remains 48-bit. Direction reversal changes display coordinates, not the retained factory control equations.

Raw encoder diagnostics expose the last valid sample already acquired by the control path, without initiating additional SPI reads.

The MON1 read-only telemetry extension groups existing diagnostics into normal four-byte UART replies. It preserves all scalar selectors and returns an overflow sentinel if a value cannot fit exactly; Studio then reads the original field. This reduces host requests and UART interrupts without requesting additional encoder or ADC conversions. The motor-control loops and flash boundaries remain unchanged.

## Calibration archives

Studio can restore a checked archive for the same motor, controller, encoder and magnet alignment with matching geometry and compatible firmware. Output must remain inhibited. The controller stages all 200 knots in RAM, validates the complete sequence and regenerates the original lookup table after explicit commit. Studio verifies the staged records before commit and reads the committed records back afterward. Keep a separate backup. A cancelled transfer before commit leaves the stored calibration unchanged; interrupted flash programming may invalidate calibration and require an onboard sweep. Do not remove power during programming.

## Flash layout

| Address range | Contents |
| --- | --- |
| `0x0000–0x79FF` | Application (31,232 bytes maximum) |
| `0x7A00–0x7BFF` | Controller identity |
| `0x7C00–0x7DFF` | Factory settings |
| `0x7E00–0x7FFF` | Calibration knots and metadata |
| `0x8000–0xFFFF` | Encoder lookup table |

The published HEX is restricted to the application region. The build manifest records the application extent, available flash and RAM usage.

### Recover settings after an interrupted rollover

When the controller's settings journal has no usable record, a complete same-board backup can supply the last usable record. Preserve a new full flash read of the failed controller before programming. Use the application HEX and `BUILD.json` that match the application in that read.

From the package directory, create a settings-only recovery image. The tool compares the firmware checksum, identity region and calibration bytes, then copies the newest usable settings record from the backup with the saved motion field cleared.

An OPEN-mode backup can also be restored when both reads have erased calibration and matching populated identity bytes. A previously uncalibrated OPEN unit with an erased settings journal can look like a new unit. When the OLED shows **No config / Press ENT**, keep the motor isolated while inspecting or recovering its flash. For deliberate first commissioning, secure the unloaded motor and press and release Enter to start the factory phase test. That test can energize the motor. Studio can read diagnostics while the controller waits for Enter.

```sh
python -m studio.core.recover_settings before.bin current.bin --application firmware/OpenSERVO42C-application.hex --output settings-recovery.hex
```

Use a programmer that can erase and verify just the settings page at `0x7C00–0x7DFF`, with motor power isolated. Read the complete flash again before restarting the controller. Verify the programmed page and every byte outside it with the same inputs.

```sh
python -m studio.core.recover_settings before.bin current.bin --application firmware/OpenSERVO42C-application.hex --verify-after programmed.bin
```

Keep the two original reads. Recovered settings include the stored EN policy, so check that policy before applying motor power.

## Operation and commissioning

Secure the motor, disconnect its mechanical load and use an appropriate current-limited supply when setting up a controller. Keep an independent hardware power cutoff available, including during calibration and PID tuning. The software Disable command is not an emergency stop. Stored enable settings can energize the motor at startup; the PC inhibit is not retained through a power cycle.

See the [commissioning checklist](../docs/factory-candidate-validation.md) and [hardware reference](../docs/hardware.md) for setup checks.

## Building from source

The [firmware build guide](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/main/development/firmware/README.md) describes the original source dependency, build scripts and verification workflow. Successful Actions builds include the generated C source, linker map, build report and application image.

[Project home](../README.md) · [Studio user guide](../studio/README.md)
