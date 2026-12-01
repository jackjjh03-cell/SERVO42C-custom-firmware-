# Factory-core development candidate

This is the primary factory-derived development candidate **within hardware-rework**. MOTOR/BRINGUP and previous factory recovery images remain for historical diagnostics and recovery; do not interchange flash layouts. It uses the pinned, factory-derived R02 C application with a minimal read-only Studio identity/ABI extension, without replacing its board startup, PWM/current regulation, ADC/DMA interrupts, motion, flash writes, calibration, menu or original UART. Upstream commit: `8b8e51611a0a497b6cec638fbcdfb0de16a47391`. The original exact assembly is also rebuilt and hash-checked in CI, but its prefix contains bytes beyond the application boundary and is deliberately not published as a programming image.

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

Or append `--dump` for a copyable report. The companion uses R02's 0x8D read-only diagnostics. It offers explicit persistent current, microsteps, EN, direction, protection, interpolation and raw tuning changes only with disabled CR_UART and idle motion, with readback. The explicit Stop & disable button sends only the recovered CR_UART disable and stop commands, then verifies the disabled state. No automatic enable, move, calibration, saved-motion or mode-changing commands are sent. Software stop is not an independent power cutoff. Calibration and normal holding/motion remain the factory controller's responsibility. No write is automatically retried. The GUI does not yet provide the custom Studio's advanced motion, tuning and trace features. The separate custom source remains available for subsequent integration. The versioned factory-core interface builds described below add guarded mode and inhibit commands; legacy R02 remains restricted to its original commissioning interface.

## Acceptance criteria

1. Build/reference parity checks pass, application fits 0x7A00 and no reserved data appears in the exported HEX.
2. Same-board backup verified, stock calibration and normal operation restored independently before changing applications.
3. R02 original settings save and persist over a power cycle; verify actual readback.
4. R02 original calibration and FOC holding/step motion verified under the same controlled conditions.
5. Only then introduce additional PC features while preserving the verified low-level control path.

This is a deliberate change of architecture, not evidence that an untested motor image is working.

## Integration with main Studio

From the normal Studio connection bar, choose **Factory core** with the selected COM port (115200/E0). The factory workspace uses the main window, automatically loads settings and polls dashboard readings on a serial worker. Diagnostics retains the full field inventory and report export. The factory protocol workspace owns the port until closed; the custom framed-protocol connection is blocked while it is open. This is a first integration step, not a translation of every advanced control. Factory settings retain original units and writes are restricted to disabled, idle CR_UART. The ACC field (0xA4) is the factory raw Q11 current-loop gain, confirmed by the recovered scaled_difference calculation; the custom controller’s tuning behavior is not assumed equivalent. Factory position PID uses Q9, not the custom Q12. The factory ABI 1 overlay modifies read-only SysInfo selectors 0xFE (identity) and 0xFD (ABI). Its published manifest confirms a successful build. The ABI 2 source adds 0xFC (volatile PC inhibit readback) and 0x8E (0=inhibit, 1=OPEN, 2=FOC, 3=UART while inhibited, 4=explicit release subject to guards). It checks the actual native gate and enable paths and rejects UART motion/calibration while inhibited. Studio reads back mode, latch and drive state. The current and position loop algorithms, calibration algorithm, timing and flash layout are not replaced. The inhibit is volatile, does not survive reboot, and is not a substitute for independently removing power. Factory startup and saved motion behavior still apply; inspect the original settings before use. The older unversioned R02 and ABI 1 cannot use these new commands. ABI 2 must pass the compiled model, link budget, host tests and physical qualification; do not infer a new HEX exists from a source commit.

## Remaining integration gates

Finite UART moves and dashboard jog, bounded motion scheduling, travel limits, trace capture, profile/auto-tuning and flash persistence verification still require native factory-core integration and qualification. Do not expose custom-framed protocol values as if they were factory commands. The December 1 diagnostic report shows ADC rail excursions with inactive compare readback and missed full-rate deadlines in the independently implemented BRINGUP; the factory-based migration addresses the scheduling architecture, but the analog cause has not been established and the new candidate has not demonstrated successful physical calibration or motion.

## ABI 3 development: native finite movement

ABI 3 adds a volatile Studio ownership flag after explicit inhibit. While owned, the original finite command 0xFD uses the factory auxiliary timer and position loop, and requires enabled/idle/no stall; continuous 0xF6 is rejected in that session. Unowned legacy UART retains its original behavior and asynchronous completion reply. Studio polls motion state, never automatically enables or changes modes, and offers finite forward/reverse commands only on ABI 3. The host caps each increment at one nominal revolution, which is not a physical travel limit. Speed remains raw until calibrated. This is development source, not proof of physical motion or a passed build. Existing factory startup behavior remains unchanged.

## Factory configuration migration

The new Motor setup page automatically reads the full configuration, displays current command in nominal 200-unit steps rather than menu indices, and applies changed fields only after fresh baseline verification. Profile files use a distinct factory schema; imports fill editors without sending commands. Batch updates stop on the first failed verification; prior individually saved settings are not rolled back. Final RAM readback is not proof of physical power-cycle persistence.

## Live encoder monitoring

Factory Studio samples the original calibrated 48-bit encoder accumulator in FOC/UART, estimates RPM from wrap-safe differences and host timestamps, displays relative position and exports sequential snapshots to CSV. It never treats OPEN or invalid calibration as a valid reference. Mode changes, long sample gaps and lost links reset the trace reference. These are host snapshots rather than control-loop measurements or an absolute travel reference.

## Native trajectories (experimental ABI 4)

The isolated trajectory research overlay adds a finite integer pulse scheduler for trapezoidal and quadratic S-shaped speed ramps, using the original factory auxiliary timer and position/current loops. For a requested finite pulse count, paired acceleration/deceleration weights sum exactly to the denominator. The scheduler emits the exact count, caps instantaneous commanded pulses per native tick to the requested rate, has a finite duration, and uses no floating-point or hardware-divider access. The selected curve and ramp length are volatile configuration, with ramp length a power of two in native ticks. This is discrete S-shaped motion, not a hardware-verified physical jerk specification. The dashboard exposes these controls only for ABI 4. ABI 3 uses the existing constant-rate native motion. The separate research workflow compares compiled size and executes the dispatcher/auxiliary timer model, without publishing an experimental HEX. Native timing and physical movement still require qualification.

## Calibrated travel windows (experimental ABI 5)

Native travel endpoints are captured with output inhibited, using fresh calibrated multi-turn encoder observations. Capture the lower endpoint first, then the upper endpoint in increasing calibrated encoder direction, then arm the window from inside it. Firmware reconciles the disabled multi-turn reference with the fresh encoder angle when the drive reinitializes position. The closed-loop motion ISR checks measured and interpolated commanded position. A violation latches PC inhibit and uses the original output-disable/compare reset sequence; no automatic fault release occurs. Studio performs an additional nominal finite-move endpoint check and exposes explicit Capture lower, Capture upper, Arm and Clear controls. OPEN cannot enforce this calibrated limit. The window is volatile and discarded on reboot. These are software limits, not physical endstops; allow stopping clearance and retain independent power removal. Clear the configured window before calibration changes. Boundary-preserving LTO ABI 5: 30,520 of 31,232 application bytes, 712 bytes available. Compiled-model travel capture, rebase, target breach and output shutdown checks passed. Physical timing and operation remain unqualified, and the overlay remains research-only.

## Primary candidate selection

The primary publication workflow builds the no-travel-limit trajectory configuration using control-native LTO. The current ADC, position interrupt, encoder I/O and motor arithmetic source files remain independently compiled. Both the unoptimized ABI 3 reference and the primary candidate must pass the linked verification tests, plus 96 current and 96 motion differential cases, before the application HEX is published. The optional travel limit implementation remains isolated in the research overlay; it is deliberately absent from the primary binary and Studio disables its controls for this image. Factory calibration and origin movement refuse to run during explicit PC inhibit, so perform ordinary local calibration before taking PC ownership. No hardware timing, physical motion, or calibration claim is made by the CI result. Prior ABI 3 application is recoverable from commit ddd82b74509e4e2044e28f8214939119e37ed7e7.
