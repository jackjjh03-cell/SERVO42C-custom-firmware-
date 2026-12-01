# Factory-core recovery baseline

This is a separate baseline **within hardware-rework**, not a replacement for the existing MOTOR/BRINGUP images. It uses the pinned, factory-derived R02 C application with a minimal read-only Studio identity/ABI extension, without replacing its board startup, PWM/current regulation, ADC/DMA interrupts, motion, flash writes, calibration, menu or original UART. Upstream commit: `8b8e51611a0a497b6cec638fbcdfb0de16a47391`. The original exact assembly is also rebuilt and hash-checked in CI, but its prefix contains bytes beyond the application boundary and is deliberately not published as a programming image.

The R02 source was previously programmed and booted; physical motor operation of this rebuilt candidate is not established. The factory routines have their original safety and error-handling limitations. Do not use this baseline to bypass an electrical fault. Do not mix this application with a custom-firmware flash layout.

## Critical recovery requirement

Before moving from MOTOR to this factory-layout application, restore the complete verified **same-board original stock backup**, using the controller's recovery programmer. The custom settings slots at 0x7600 and 0x7800 are inside the factory application region, and a custom LUT may not be accompanied by valid factory knots/markers. Preserve identity and board-specific calibration; never use another controller's dump. Check stock operation before switching. The application candidate contains only 0x0000–0x79FF and never includes device identity, factory settings or calibration. Do not mass erase to install the application candidate. If the backup cannot be verified, do not switch.

Original factory enable behavior applies, including possible startup torque/movement when stored settings enable it. Uncouple the motor, use a current-limited supply and independent power cutoff, and check stored mode/current/EN and saved UART motion before applying motor power. Do not select OPEN to bypass an encoder fault.

## Build / PC interface

The factory-core workflow checks out the exact upstream R02 source and original assembly at the pinned commit; builds with the reference LLVM toolchain; runs the upstream R02 verification targets; exports and independently checks every application HEX byte and checksum; packages provenance and the legacy client. The factory-core build output is kept separate from the custom application images.

For the factory-core candidate, use the original OLED menu for calibration and mode selection. UART diagnostics require UART configured on the board (e.g. address E0 and 115200). Do not connect the existing custom Studio protocol to this image; use:

```
python -m pip install pyserial
python tools/factory_core/factory_studio.py COM12 --baud 115200 --address 0xE0
```

Or append `--dump` for a copyable report. The companion uses R02's 0x8D read-only diagnostics. It offers explicit persistent current, microsteps, EN, direction, protection, interpolation and raw tuning changes only with disabled CR_UART and idle motion, with readback. The explicit Stop & disable button sends only the recovered CR_UART disable and stop commands, then verifies the disabled state. No automatic enable, move, calibration, saved-motion or mode-changing commands are sent. Software stop is not an independent power cutoff. Calibration and normal holding/motion remain the factory controller's responsibility. No write is automatically retried. The GUI does not yet provide the custom Studio's advanced motion, tuning and trace features. The separate custom source remains available for subsequent integration.

## Acceptance criteria

1. Build/reference parity checks pass, application fits 0x7A00 and no reserved data appears in the exported HEX.
2. Same-board backup verified, stock calibration and normal operation restored independently before changing applications.
3. R02 original settings save and persist over a power cycle; verify actual readback.
4. R02 original calibration and FOC holding/step motion verified under the same controlled conditions.
5. Only then introduce additional PC features while preserving the verified low-level control path.

This is a deliberate change of architecture, not evidence that an untested motor image is working.

## Integration with main Studio

From the normal Studio connection bar, choose **Factory core** with the selected COM port (115200/E0). The factory protocol panel owns the port until closed; the custom framed-protocol connection is blocked while it is open. This is a first integration step, not a translation of every advanced control. Factory settings retain original units and writes are restricted to disabled, idle CR_UART. The ACC field (0xA4) is the factory raw Q11 current-loop gain, confirmed by the recovered scaled_difference calculation; the custom controller’s tuning behavior is not assumed equivalent. Factory position PID uses Q9, not the custom Q12. The firmware overlay modifies only two read-only SysInfo selectors, 0xFE (identity) and 0xFD (ABI); the exhaustive upstream UART test is updated to verify both. The motor-control, calibration, PWM timing and flash layout source remain unchanged. The older unversioned R02 is explicitly recognized. No claim of physical operation or successful build until the workflow completes.
