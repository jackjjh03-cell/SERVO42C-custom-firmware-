# OpenSERVO42C Firmware

> [!WARNING]
> **Development firmware, not a stable release.** Energized calibration has produced electrical faults and saturated current-feedback readings. Do not run the MOTOR image on a working machine or bypass protection to force operation.

[Project overview](../README.md) | [Studio user guide](../studio/README.md)

## Firmware images

| Image | Purpose |
| --- | --- |
| `BRINGUP-development.hex` | Read-only hardware diagnostics with motor output intentionally inhibited. |
| `MOTOR-development.hex` | Motor control, motion planning, settings, tuning and calibration. Not hardware-qualified. |

Main contains MOTOR 0.1.3 and BRINGUP 0.1.2. Download [MOTOR-development.hex](MOTOR-development.hex), [BRINGUP-development.hex](BRINGUP-development.hex), [build information](BUILD-INFO.txt) and [SHA-256 checksums](SHA256SUMS.txt), or get matching firmware and source from a successful [main-branch build](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/open-firmware.yml). These are development images, not stable releases.

## Hardware and programming

Designed for the original MKS SERVO42C with HC32L130F8UA, MT6816 encoder, OLED and Step/Dir/EN inputs. Other revisions have not been qualified.

Use an appropriate external HC32 programmer. Verify two complete 64 KiB factory reads from the exact controller, keep both backups private and establish a restore procedure before modifying flash. Do not use mass erase with these application-only images. See the [bench validation procedure](../docs/bench-validation.md).

Use BRINGUP first on a secured, unloaded motor with independent power removal. See the [scope testing guide](../docs/bringup-scope.md). Inhibited register readback does not establish physical switching safety.

## Operating modes

| Mode | Operation |
| --- | --- |
| Closed-loop Step/Dir | Closed-loop Step/Dir control with encoder feedback. An external motion controller generates pulses. |
| Open-loop Step/Dir | Step/Dir operation without closed-loop position correction; encoder and electrical protections remain active. |
| Position | Absolute or relative position moves using the internal planner. |
| Velocity | Signed speed with acceleration and deceleration limits. |
| Jog | Signed rate for a limited duration. |
| Torque | Time-limited signed raw-current demand. Not qualified. |

Select a mode in Studio with output disabled. Main does not save the selected mode across restart. **MOTOR 0.1.3 can automatically arm relative closed-loop Step/Dir at startup** when saved settings and verified calibration are present, external EN permits and feedback is healthy; absolute travel limits prevent that startup behavior. Do not rely on automatic holding to secure a load. Disabling or a fault cancels active demand; acknowledgment does not resume movement or restore a lost reference.

## Motion, settings and protection

The firmware uses 65,536 calibrated counts per motor revolution (raw encoder: 16,384 positions). Studio converts position and speed to familiar units. Current and load values are raw ADC counts and normalized percentages, not calibrated amperes.

Position moves support trapezoidal and quintic S-curve profiles. PID gains use Q12 scaling, with integral limiting, anti-windup and derivative on measurement. Drive settings include motor geometry, microsteps, direction, enable polarity and current/compare limits.

Protection covers following error, stall, encoder, electrical, timing and travel faults. Monitor/warn/protect applies to configurable noncritical faults, not critical interlocks. Travel limits need a known physical reference. Software limits and serial disable are not substitutes for independent hardware stops.

Applying settings changes RAM; saving stores the active settings in flash and invalidates the mechanical reference. Keep the original board-specific encoder correction table backed up.

## BRINGUP diagnostics

Connect Studio to open the Diagnostics workspace. Rotate the shaft by hand to check the encoder; inspect raw ADC readings and offsets, acquisition continuity, missed ticks, UART drops, input status and acquisition registers. The newer diagnostic extensions are not part of this branch.

The OLED Menu button opens the list, Next scrolls and Enter selects the highlighted item. Menu returns; Next also cycles diagnostic pages. The pages show overview, encoder, ADC and inputs. BRINGUP cannot arm the motor, run a sweep or write configuration/calibration.

Use the [scope testing guide](../docs/bringup-scope.md) for expected readings and safe measurement boundaries. Copy the report before restarting; see [GitHub Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues) for reporting instructions.

## Flash layout

| Address | Contents |
| --- | --- |
| `0x0000–0x75FF` | Application (30,208 bytes) |
| `0x7600–0x77FF` | Custom settings slot 0 |
| `0x7800–0x79FF` | Custom settings slot 1 |
| `0x7A00–0x7BFF` | Reserved identity |
| `0x7C00–0x7DFF` | Reserved original settings |
| `0x7E00–0x7FFF` | Reserved calibration metadata |
| `0x8000–0xFFFF` | Encoder correction table |

The target has 8 KiB SRAM with a 2 KiB stack reservation. The linker enforces the application and RAM boundaries. The factory application can occupy the custom settings region; restoring the original application alone is not a substitute for a full board-specific backup.

## Building from source

Run from the repository root with CMake, a C compiler and Python with Tcl/Tk:

```sh
cmake -S . -B build/open
cmake --build build/open
ctest --test-dir build/open --output-on-failure
```

ARM builds require Clang, LLD and nm on PATH (or set ARM_CLANG, ARM_LLD and ARM_NM):

```sh
python tools/check_arm.py
python tests/test_link_budget.py
python tools/check_target_link.py --bringup --optimized --output BRINGUP-development.hex
python tools/check_target_link.py --motor --optimized --output MOTOR-development.hex
```

The exporter rejects addresses outside the application area and refuses to overwrite existing files. A successful build is not hardware qualification.

## Source layout

| Directory | Purpose |
| --- | --- |
| application | Target entry point and integration |
| core | Control, drive, settings and calibration |
| motion | Trajectory generation |
| communication | UART and command handling |
| hal | Peripheral drivers |
| include | C headers |
| target | Startup, linker and ARM runtime |

See the [hardware reference](../docs/hardware.md), [protocol](../docs/protocol.md), [memory and timing](../docs/memory-and-timing.md) and [known electrical issue](../docs/energized-feedback-audit.md) for implementation details.
