# Controller firmware

The sole active application is [R02-application.hex](r02-development/R02-application.hex). Its exact build commit, extent and SHA-256 are in [R02-BUILD.json](r02-development/R02-BUILD.json). Download the matching firmware and Studio from [successful builds](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml).

The source is generated from a pinned factory checkout plus the [integration tools](../tools/factory_core/). The compiled source archive, verification logs and map are available with the matched build.

## Installation and recovery

Verify two complete independent 64 KiB backups of the same controller. Use an appropriate HC32 programmer and retain the original calibration. Never mass erase to install the application. Restore the original same-board stock backup first if returning from the obsolete independent MOTOR/BRINGUP layout.

| Flash range | Purpose |
|---|---|
| 0x0000–0x79FF | Application (31,232 bytes maximum) |
| 0x7A00–0x7BFF | Reserved identity |
| 0x7C00–0x7DFF | Native settings |
| 0x7E00–0x7FFF | Native calibration knots/metadata |
| 0x8000–0xFFFF | Factory encoder lookup table |

The older [physically calibrated baseline](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/41fb67ea5d99c4db4c120f606cdfae265eb1f674/firmware/factory-core/FACTORY-CORE-R02-application.hex) is retained unchanged. Use [the qualification sequence](../docs/factory-candidate-validation.md) before energized tests. Stored native settings may enable movement at boot. Use a secured unloaded motor and independent power removal. The current build is experimental, not hardware-qualified.

OPEN/FOC retain external STEP/DIR; UART diagnostics and settings remain available in all normal modes. Studio can select modes while inhibited. The original encoder sweep remains the calibration foundation. The archive contains the independent MOTOR/BRINGUP images and source; those are not current updates.
