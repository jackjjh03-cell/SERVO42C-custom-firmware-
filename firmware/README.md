# Firmware

The firmware is intended for the original MKS SERVO42C using the HC32L130F8UA and MT6816 encoder. It retains the factory motor-control routines, calibration and flash layout.

## Downloads

- [Current HEX](r02-development/R02-application.hex)
- [Build information and checksum](r02-development/R02-BUILD.json)
- [Matching firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)

## Flashing

Use a compatible HC32 programmer. Read the full 64 KiB flash twice and confirm that both backups match before programming the new application.

**Do not mass erase.** The HEX contains only the application. Leave the original identity, settings and calibration data intact. If an older custom firmware used a different flash layout, restore your original backup first.

Studio can prepare a recovery image using supported backups, but flashing is done with an external programmer.

## Modes

| Mode | Description |
|---|---|
| OPEN | Open-loop STEP/DIR |
| FOC | Closed-loop STEP/DIR with encoder feedback |
| UART | Position, velocity, jog and experimental raw torque commands |

UART remains available for normal monitoring and settings in all three modes. Disable the motor before changing its operating mode or settings in Studio.

The OLED menu includes calibration, UartBaud and UartAddr, including in the restricted menu. A saved baud of zero defaults to 115200 at startup. The controller may need its initial onboard calibration before serial communication starts.

The position PID uses the original Q9 gains. Current-loop gain and PWM limit are separate settings. Current and torque values are raw controller units, not calibrated amps or Nm.

## Flash layout

| Address range | Contents |
|---|---|
| `0x0000–0x79FF` | Application (31,232 bytes maximum) |
| `0x7A00–0x7BFF` | Identity |
| `0x7C00–0x7DFF` | Factory settings |
| `0x7E00–0x7FFF` | Calibration knots and metadata |
| `0x8000–0xFFFF` | Encoder lookup table |

See the build manifest for the current application size and remaining flash space.

## Building and testing

See the [build tools](../tools/factory_core/README.md) for the source and build procedure. Generated source, build reports and the linker map are included with successful builds.

Start with a secured, unloaded motor, a current-limited supply and a separate way to cut motor power. Stored settings can energize the motor at startup, and the PC inhibit does not survive a reboot. See the [test procedure](../docs/factory-candidate-validation.md).

Travel limits and calibrated torque control are not currently supported.

[Studio](../studio/README.md) | [Project home](../README.md)

The development firmware now integrates the qualified independent acceleration/deceleration scheduler (ASY1). Use the matching Studio package; older firmware remains compatible with linked ramps. All primary build and regression gates must pass before publication. Physical operation still needs bench testing. For rollback to the previous verified symmetric-ramp build, use the HEX and Studio at commit 3a1ddc4c508d8bd109928d4266acff6cece71959.
