# SERVO42C custom firmware — development v0.1.1

Independent firmware for the stock HC32L130F8UA MKS SERVO42C, developed from hardware evidence documented in the [separate V1.1.3 reconstruction repository](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation). This repository contains the independent implementation and PC application, not the reconstructed factory firmware.

The motor application includes six control modes (CNC, position, velocity, jog, torque and open loop), position and current control, fault protection, travel-limit teaching, persistent configuration, encoder calibration and OLED status/setup controls. Studio supports configuration, motion commands, calibration, diagnostics, recorded PID trials and supervised gain search. Firmware and Studio are development builds: host tests and target links are not evidence of safe physical operation.

## Development build

From the repository root:

```sh
cmake -S . -B build/open
cmake --build build/open
ctest --test-dir build/open --output-on-failure
python tests/test_link_budget.py
python tools/check_target_link.py --motor --optimized
```

Host tests require a C compiler, CMake, Python 3.8+ and Tk for Studio queue tests. Target linking requires ARM-capable Clang, LLD and `nm` (overrides: `ARM_CLANG`, `ARM_LLD`, `ARM_NM`). The motor build requires size optimization. The acquisition variant (`--bringup --optimized`) does not authorize motor output.

An optional `--output path.hex` exports only file-backed application flash from an optimized application link. It refuses existing output files and data outside `0x0000–0x75ff`. It does not create a full device backup or authorize flashing. Before physical testing, retain a complete board-specific flash backup and establish recovery; never use mass erase with an application-only HEX.

## Studio

On Windows, install Python with Tcl/Tk enabled, extract the entire development source archive and open the extracted repository folder. Run `setup_studio.cmd` once to install the pinned serial dependency, then double-click `start_studio.cmd` whenever needed. Setup installs into your Python user environment and does not change firmware. The launcher does not install packages, connect to a controller or send motor commands automatically.

From the repository root, the equivalent command-line procedure is:

```sh
python -m pip install -r studio/requirements.txt
python -m studio.app
```

Studio refreshes serial ports at startup; select the controller and connect explicitly. Read the controller settings before editing, or load a profile into the editors. Invalid settings are rejected locally before being queued, and reconnecting clears old configuration edits. Applying a group changes RAM only; saving is a separate operation.

Python 3.8/Tk 8.6 compatibility is intended; Windows 7 has not been independently tested. Serial disable is not an emergency stop. Keep motor output disabled and external EN inactive during settings and LUT programming. Calibration sweeps require an uncoupled motor.

See [hardware evidence](docs/hardware.md), [protocol](docs/protocol.md), [memory and timing budgets](docs/memory-and-timing.md), and [bench validation](docs/bench-validation.md). Source migrated from [development commit `7626d1c`](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation/commit/7626d1c76c958e6865a120e7a77f2e99a822f95f). The earlier development history and factory reference remain in that repository.
