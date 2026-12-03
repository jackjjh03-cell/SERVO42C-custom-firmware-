# OpenSERVO42C firmware

The firmware is intended for the original MKS SERVO42C with an HC32L130F8UA microcontroller and MT6816 magnetic encoder. It retains the factory position and current control loops, encoder calibration, nonvolatile settings and flash layout. Additional commands allow Studio to configure the controller, plan movements, tune gains and monitor its operation.

## Downloads

- [Application HEX](r02-development/R02-application.hex)
- [Build manifest and checksums](r02-development/R02-BUILD.json)
- [Matching firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)

Use the firmware and Studio from the same successful build. The manifest identifies the exact source revision, image checksums and memory usage.

## Programming

Use a compatible HC32 ISP programmer, such as the HDSC/XHSC programming utility.

1. Confirm the controller hardware and establish a programmer connection.
2. Read the entire 64 KiB flash twice and compare the backups. Retain both copies privately.
3. Select the OpenSERVO42C application HEX and program only the application area.
4. Before booting the firmware, read back the entire flash and check that the application matches the new image and that the reserved regions match your original backup.
5. Reboot, check the OLED menu and perform onboard calibration if required.
6. Set the UART baud rate and address to match Studio.

**Do not mass erase the chip.** The HEX does not contain board identity or encoder calibration data. If a previous firmware used a different flash layout, restore the original same-board backup before installing OpenSERVO42C.

With Studio disconnected and motor power off, open **Advanced tools > Firmware update and verification** to check backups, locate the programmer, select the application image and verify a post-programming readback. Programming itself is performed by the external ISP utility. **Advanced tools > Create recovery HEX** combines the application with verified backups from the same board.

## Operating modes

| Mode | Motor control |
| --- | --- |
| OPEN | Open-loop external STEP/DIR |
| FOC | Closed-loop external STEP/DIR with encoder feedback |
| UART | Serial position, jog, continuous velocity and bounded raw torque commands |

UART communication remains available for configuration and monitoring in all three modes. The OLED provides local mode selection, calibration, UART baud/address and enable settings. Initial calibration may need to be completed onboard before the serial interface becomes available.

Supported baud rates: 9600, 19200, 25000, 38400, 57600 and 115200. Addresses range from E0 to E9. A stored baud value of zero defaults to 115200.

## Motor control and motion profiles

UART position movements use the factory motor-control path with constant-speed, trapezoidal or S-curve pulse scheduling. Acceleration and deceleration can be configured independently with the matching Studio package.

A normal stop of a Studio-controlled velocity or hold-to-jog movement stops pulse progression and leaves the position loop active. STOP / Disable, lease expiration and protective faults use the output shutdown path instead. Studio verifies the resulting controller state before admitting another movement.

The controller stores one native settings record; separate mode profiles are managed by Studio on the PC. Position-loop gains use the factory Q9 format. Current-loop gain, PWM limit and OPEN Ma are separate settings. Electrical feedback and raw torque demand are not calibrated amperes or N·m. Software travel limits are not enabled.

## Flash layout

| Address range | Contents |
| --- | --- |
| `0x0000–0x79FF` | Application (31,232 bytes maximum) |
| `0x7A00–0x7BFF` | Controller identity |
| `0x7C00–0x7DFF` | Factory settings |
| `0x7E00–0x7FFF` | Calibration knots and metadata |
| `0x8000–0xFFFF` | Encoder lookup table |

The published HEX is restricted to the application region. The build manifest records the application extent, available flash and RAM usage.

## Operation and commissioning

Secure the motor, disconnect its mechanical load and use an appropriate current-limited supply when setting up a controller. Keep an independent hardware power cutoff available, including during calibration and PID tuning. The software Disable command is not an emergency stop. Stored enable settings can energize the motor at startup; the PC inhibit is not retained through a power cycle.

See the [commissioning checklist](../docs/factory-candidate-validation.md) and [hardware reference](../docs/hardware.md) for setup checks.

## Building from source

The [firmware build guide](../tools/factory_core/README.md) describes the original source dependency, build scripts and verification workflow. Successful Actions builds include the generated C source, linker map, build report and application image.

[Project home](../README.md) · [Studio user guide](../studio/README.md)
