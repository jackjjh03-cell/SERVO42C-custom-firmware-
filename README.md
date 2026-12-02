# OpenSERVO42C

Custom firmware and a desktop utility for the MKS SERVO42C closed-loop stepper driver. The firmware is based on the original factory code, with additional motor controls, settings and diagnostics accessible through OpenSERVO42C Studio.

## Features

- OPEN, FOC and UART operating modes
- STEP/DIR control in OPEN and FOC, with UART communication still available
- Position, velocity, jog and experimental raw torque control in UART mode
- Separate settings profiles for each mode
- Trapezoidal and S-curve motion profiles
- Onboard and PC-controlled calibration
- PID tuning, live graphs and diagnostic reports
- Original-style OLED menu

## Downloads

- [Firmware HEX](firmware/r02-development/R02-application.hex)
- [Build information and checksum](firmware/r02-development/R02-BUILD.json)
- [Firmware and Studio packages](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml)

The firmware is intended for the HC32L130F8UA version of the SERVO42C with an MT6816 encoder. Make a full backup of your controller before flashing. Do not mass erase the chip, as the original settings and encoder calibration need to be preserved.

## OpenSERVO42C Studio

Studio handles motor setup, tuning, movement and live monitoring. You can leave the controller in OPEN or FOC and still read and change its settings over UART. For direct motor control from the PC, switch to UART mode.

The settings are split into System, OPEN, FOC and UART tabs. Each mode can have its own profile saved on the PC, so tuning UART does not mean losing your preferred FOC settings. Studio loads the saved profile when you change modes through the application.

To get started:

1. Extract the project and install Python with Tk support.
2. Run `setup_studio.cmd`.
3. Open `Start Studio.vbs`.
4. Select your COM port and click **Connect controller**.

The default connection is 115200 baud, address E0. Both can be changed in the controller menu and in Studio's UART settings.

## More information

- [Firmware and programming](firmware/README.md)
- [Studio setup and controls](studio/README.md)
- [Building the firmware](tools/factory_core/README.md)
- [Arduino bench testing utility](tools/SERVO42C_Bench_Tester/README.md)
- [Hardware notes](docs/hardware.md)
- [Testing procedure](docs/factory-candidate-validation.md)

## Development

The project is still under development. Automated builds and regression tests run through GitHub Actions, but testing on the actual controller is not complete.

If you run into a problem, open an [issue](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues) with your firmware build, hardware setup and a report from Studio. Do not share full controller backups.

Licensed under [MIT](LICENSE). See [NOTICE](NOTICE.md) for details on the [factory firmware reconstruction](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation) used by this project. Not affiliated with Makerbase.
