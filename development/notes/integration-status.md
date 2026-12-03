# Current integration status

The active project is on `main`. The application is built from the pinned factory reconstruction with the integration scripts in [firmware build tools](../firmware/). The current firmware and exact build information are in [firmware](../../firmware/). Use the manifest rather than a hardcoded application size or historical commit when identifying the latest build.

## Firmware

- Original factory current regulation, position control, encoder lookup and calibration form the motor-control foundation.
- The original settings and calibration flash layout is retained. The exact 1280-entry Q14 sine table is expanded into RAM at reset to save application space.
- OPEN and FOC retain external STEP/DIR control; UART provides position, velocity, timed jog and experimental raw torque control.
- UART diagnostics and configuration remain available in all three normal operating modes. UART initialization follows normal startup and initial local calibration. See [UART audit](uart-audit.md).
- The OLED provides the original-style compact dashboard, Calibrate, UartBaud and UartAddr. The restricted menus reuse the original UART callbacks.
- PC inhibit, explicit mode changes, bounded leases, verified settings writes and native protection checks guard direct control. Leased motion stops on expiry; no renewal occurs on reconnect.
- Remote calibration uses the native sweep in the foreground, with progress, cancellation and committed-knot readback. Same-assembly archives can be restored through verified RAM staging and explicit native flash commitment.
- Local UART Disable preserves stationary motor output and saved baud settings; active UART movement blocks local transport shutdown.
- Travel limits are excluded. Raw torque demand is not calibrated torque.

## Studio

- Native UART transport, separate operating-mode and movement selectors, live dashboard and diagnostics. Confirmed stationary EN Hold can be retained on serial disconnect; an unavailable link after stationary Hold requires explicit acknowledgement of unknown current state.
- System settings and three PC-stored mode profiles. Explicit mode changes restore saved settings with the motor inhibited; no automatic profile write on connection.
- Settings and motion use confirmed native state rather than an exact firmware version. Unknown control state keeps writes disabled.
- PID tuning trials, trace export, diagnostic report and read-only serial console.
- Offline recovery from matching same-board backups without altering the reserved region.

## Build checks

The [build workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/factory-core.yml) checks the reference reconstruction, generated-source audit, native compiled command and calibration tests, UART packet and IRQ tests, 192 factory control comparisons, flash limits, Linux and Windows Studio tests, and GUI smoke tests.

The separate OpenSERVO42C-development build artifact includes the source archive, linker map and test reports. The matching user package contains firmware, runtime software and user documentation. See the [bench procedure](../../docs/factory-candidate-validation.md) for physical measurements and operation checks.

## Source preservation

Use the explicit integration boundaries in `check_factory_source.py`. Keep the original motor math, calibration storage/lookup, current feedback and hardware initialization intact when adding interface features. The historical calibrated snapshot and previous development work remain in Git history.
