# Firmware build and native interface

This directory contains the source generation, native protocol and regression tools used by the active firmware and Studio.

## Source foundation

The application is generated from the factory reconstruction at commit `8b8e51611a0a497b6cec638fbcdfb0de16a47391` in [OpenSERVO42C-Firmware-Decompilation](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation).

Integration overlays add diagnostics, PC inhibit/ownership, mode selection, finite movement profiles, leased motion, calibration status, UART menu access and the compact OLED presentation. The native control math and reserved flash layout are preserved. The sine table is expanded into RAM at startup rather than changing its numerical contents.

## Build

The [factory-core workflow](../../.github/workflows/factory-core.yml) is the authoritative build procedure. It checks out the pinned source, builds the reference assembly and factory C application with the specified LLVM toolchain, applies the active overlays, and builds the candidate using boundary LTO.

The workflow verifies:
- Exact reference assembly and generated-source preservation.
- Compiled native UART, calibration, mode, motion and protection regressions.
- 192 stock-control comparisons of current and motion interrupt behavior.
- Application and reserved-region boundaries, HEX format and SHA-256.
- Linux/Windows Studio tests, GUI smoke tests and trajectory sanitizer tests.

The sole published application and manifest are under [firmware/r02-development](../../firmware/r02-development/). The matching GitHub Actions artifact also includes generated source, linker map and verification reports. Publication occurs only after the required jobs pass.

## Native interface

`factory_studio.py` implements the controller UART transport, native configuration reads/writes and motion commands. Studio also uses `factory_motion.py` and `factory_tuning.py`. These are shared dependencies, not separate firmware versions.

UART diagnostics use the native 0x8D selector protocol. The application adds capability/status queries and guarded operations without replacing the original factory serial format. Studio requires confirmed output inhibit for persistent configuration changes and verifies readback; writes are not automatically retried.

The active build enables trajectory profiles but excludes experimental travel limits. The research generator retains optional source paths for comparative development; these are not separate published images.

[Studio guide](../../studio/README.md) | [Firmware guide](../../firmware/README.md) | [Integration status](../../docs/r02-integration-status.md)
