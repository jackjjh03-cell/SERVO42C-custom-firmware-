# OpenSERVO42C Firmware

> [!WARNING]
> Experimental firmware. Physical motor operation and electrical behavior of the current build still require verification.

## Download

- [Current application HEX](r02-development/R02-application.hex)
- [Build manifest and SHA-256 checksums](r02-development/R02-BUILD.json)
- [Matching firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)

The firmware targets the original MKS SERVO42C equipped with an HC32L130F8UA microcontroller and MT6816 encoder. Other board revisions and controller models have not been qualified.

## Programming

1. Verify stock operation and make two independent, identical 64 KiB flash backups of the same controller.
2. Verify the application HEX checksum against the build manifest.
3. Use a suitable HC32 programmer to update only the application region. **Do not mass erase.**
4. Preserve the original board-specific identity, settings and encoder calibration.
5. Test with a secured, unloaded motor, appropriate current-limited supply and independent power removal.

If the controller previously ran an incompatible custom flash layout, restore its complete original same-board backup before programming. Never use another board's backup. Studio can prepare a verified private recovery HEX for supported backups, but it does not program the controller.

## Operating modes

| Mode | Description |
|---|---|
| OPEN | External STEP/DIR without closed-loop position correction |
| FOC | External STEP/DIR with native encoder-based position correction |
| UART | Direct serial position, velocity and jog commands; experimental raw torque |

UART communication is independent of motor-control mode during normal operation. System settings and mode selection are available through Studio while output is inhibited. The controller retains the original shared settings record; Studio manages separate mode profiles on the PC.

The OLED retains its compact native menu and calibration routine. UartBaud and UartAddr are accessible in the normal and restricted menus. A zero saved baud defaults to 115200 at normal startup; other stored baud and address values are retained. Initial calibration may be required before UART becomes available. Do not use OPEN to bypass an encoder fault.

The original position loop uses Q9 gains. Current-loop gain and PWM limits are separate raw native settings. Native PWM and ADC values are not calibrated amperes. Finite UART moves use the factory auxiliary timer and selectable motion profiles; velocity/jog/torque use bounded leases. Raw torque is experimental, not a calibrated torque command.

## Flash layout

| Address range | Contents |
|---|---|
| `0x0000–0x79FF` | Application (31,232 bytes maximum) |
| `0x7A00–0x7BFF` | Reserved identity |
| `0x7C00–0x7DFF` | Factory settings |
| `0x7E00–0x7FFF` | Calibration knots and metadata |
| `0x8000–0xFFFF` | Encoder lookup table |

The latest verified build occupies 30,428 application bytes, leaving 804 bytes before the reserved region. Consult the manifest for future build sizes. No additional persistent flash layout is introduced.

## Source and verification

The firmware is generated from the pinned factory source with the [integration tools](../tools/factory_core/README.md). The matching build includes generated source, linker map, compiled verification and source audit. The original current/position loop, encoder lookup and calibration algorithms remain the foundation.

A successful build is not hardware qualification. Stored settings can cause torque or movement on boot; the volatile PC inhibit does not survive a reboot. Follow the [bench qualification procedure](../docs/factory-candidate-validation.md). Travel limits and calibrated torque control are not implemented in the current build.

[Project overview](../README.md) | [Studio guide](../studio/README.md)
