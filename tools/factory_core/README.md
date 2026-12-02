# Factory-derived build

The sole active firmware is the R02 application on main. The pinned upstream is `8b8e51611a0a497b6cec638fbcdfb0de16a47391` in [OpenSERVO42C-Firmware-Decompilation](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation).

The [factory-core workflow](../../.github/workflows/factory-core.yml) reconstructs the exact reference, applies the integration overlays in order, compiles with the reference LLVM toolchain, runs the compiled native tests and 192 stock-control comparisons, audits preserved source, and verifies exported HEX and manifest. Generated source, map and reports accompany each matched build. The native current and position loops, encoder lookup, calibration algorithm and factory reserved flash format remain the foundation.

The normal desktop interface is [Studio](../../studio/README.md). The native protocol client and tuning/motion modules here are required by Studio. No independent MOTOR/BRINGUP firmware is built or published. The experimental travel-limit source remains in the research overlay because the generator supports historical variants, but the active build explicitly excludes travel limits.

See [firmware](../../firmware/README.md), [qualification](../../docs/factory-candidate-validation.md), [integration status](../../docs/r02-integration-status.md) and the [historical archive](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/229472629d0000b08b6689df932932479263b9b4).
