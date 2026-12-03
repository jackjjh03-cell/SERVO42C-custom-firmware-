# OpenSERVO42C

OpenSERVO42C is custom firmware and desktop software for the MKS SERVO42C closed-loop stepper motor driver. It adds serial motor control, configuration, PID tuning and live monitoring while retaining the original motor-control and encoder calibration routines.

OpenSERVO42C Studio brings these features together in a single desktop application, allowing the controller to be configured and operated without navigating the onboard menu.

## Downloads

| Download | Description |
| --- | --- |
| [OpenSERVO42C firmware](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/raw/refs/heads/main/firmware/OpenSERVO42C-application.hex) | Ready-to-flash HEX file |
| [OpenSERVO42C Studio](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) | Desktop application with matching firmware and documentation |

For Studio, open the latest successful build and download the `OpenSERVO42C-matched` archive under **Artifacts**. GitHub may require you to sign in.

[Flashing instructions](firmware/README.md) · [Studio user guide](studio/README.md)

## OpenSERVO42C Studio

![OpenSERVO42C Studio dashboard with motor controls, live encoder feedback and position graph](docs/assets/studio-dashboard.png)

*Studio dashboard displaying example telemetry.*

## Features

- **Motor control:** OPEN, FOC and UART modes, with serial configuration and monitoring available in all three.
- **Motion:** Incremental and absolute positioning, continuous rotation, hold-to-jog, and constant-speed, trapezoidal and S-curve profiles with independent acceleration and deceleration.
- **Configuration:** Separate settings for each operating mode, with reusable motor and motion profiles saved on the PC.
- **PID tuning:** Automatic tuning, manual gain adjustment, response graphs and motor performance tests.
- **Encoder calibration:** Onboard and PC-controlled calibration, calibration backup and restoration for the same motor assembly, live encoder position and synchronized position zero.
- **Motor hold:** Stationary position hold when disconnecting with EN set to Hold, with separate controls for stopping motion and disabling output.
- **Live monitoring:** High-speed UART telemetry, configurable graphs, CSV export, fault information and diagnostic reports.

## Hardware compatibility

OpenSERVO42C is intended for the original MKS SERVO42C with the HC32L130F8UA microcontroller and MT6816 magnetic encoder. Check your board revision before flashing; other SERVO models are not interchangeable.

A 3.3 V USB-to-UART adapter is required for serial communication. See the [hardware reference](docs/hardware.md) for additional information.

## Getting started

1. Follow the [flashing instructions](firmware/README.md) to back up the controller and install the firmware without overwriting its reserved flash regions.
2. Complete the onboard encoder calibration if required.
3. Extract the Studio archive. On Windows, install Python with Tcl/Tk support, run `setup_studio.cmd` and open `Start Studio.vbs`.
4. Connect the USB-to-UART adapter using a common ground and crossed TX/RX connections.
5. Select the serial port, baud rate and address in Studio (normally 115200 baud and E0), then click **Connect controller**.

Studio supports Windows and Linux. Use Python 3.8 on Windows 7. See the [Studio user guide](studio/README.md) for Linux setup and detailed operating instructions.

Connecting Studio does not enable the motor. Secure the motor before enabling output and keep an independent means of disconnecting motor power.

**Note:** The firmware is experimental; physical hardware validation is still pending.

## Support

If you encounter a problem, open an [issue](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues) with your controller revision, firmware version and a Studio diagnostic report if available.

The [firmware folder](firmware/) contains the current HEX and [build information](firmware/BUILD.json). Source and build details are available in the [development directory](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/main/development).

## License

Released under the [MIT License](LICENSE). Based on the [OpenSERVO42C factory firmware reconstruction](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation); see [NOTICE](NOTICE.md) for attribution. OpenSERVO42C is independent and is not affiliated with Makerbase.
