# Firmware build tools

The current firmware is built from the [factory firmware reconstruction](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation), pinned at commit `8b8e51611a0a497b6cec638fbcdfb0de16a47391`.

The scripts here apply the changes for Studio communication, mode selection, motion profiles, calibration status and the OLED menu. The factory current and position loops, encoder lookup and calibration routines are retained. The sine table is expanded into RAM at startup to save flash space without changing its values.

## Build

See [factory-core.yml](../../.github/workflows/factory-core.yml) for the complete build steps and LLVM toolchain. The workflow builds the original reference and the modified application, using boundary LTO for the latter.

Each build checks the original assembly hash, changes to factory source, UART commands, packet handling, receive/transmit interrupts, calibration, motion and protection. It also runs 192 comparisons of the compiled current and position interrupt routines against the stock reference. Studio tests run on Linux and Windows.

Once the checks pass, the HEX and manifest are published in [firmware/r02-development](../../firmware/r02-development/). The Actions package also includes generated source, the linker map and test logs.

## Studio dependencies

- `factory_studio.py` - UART transport, settings and motor commands
- `factory_motion.py` - finite movement calculations
- `factory_tuning.py` - PID tuning trials

Diagnostics use the original 0x8D selector protocol with additional status and capability queries. Setting writes require confirmed inhibit and readback. Failed writes are not automatically retried.

The build includes motion profiles but does not enable travel limits.

[Project home](../../README.md) | [Studio](../../studio/README.md)
