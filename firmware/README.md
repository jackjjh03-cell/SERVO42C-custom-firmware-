> [!IMPORTANT]
> **Development foundation: pinned R02.** The controller successfully booted and calibrated with the factory-derived R02 candidate. Its exact image is [pinned here](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/41fb67ea5d99c4db4c120f606cdfae265eb1f674/firmware/factory-core/FACTORY-CORE-R02-application.hex), SHA-256 `91ae9970a67820764909e11d063db1ef0b079f250103ef67c78f777991425086`. The independent MOTOR runtime failed physical testing and is no longer the development foundation. Do not flash its images for this integration. The full Studio code and MOTOR feature implementations remain available for incremental migration.

# OpenSERVO42C Firmware

> [!WARNING]
> **Development firmware, not a stable release.** Energized calibration has produced electrical faults and saturated current-feedback readings. Do not run the MOTOR image on a working machine or bypass protection to force operation.

[Project overview](../README.md) | [Studio user guide](../studio/README.md)

## Firmware images

The native R02 image is the foundation. Independent MOTOR and BRINGUP images described below are archived experiments, not R02 updates.

| Image | Purpose |
| --- | --- |
| `BRINGUP-development.hex` | Read-only hardware diagnostics with motor output intentionally inhibited. |
| `MOTOR-development.hex` | Motor control, motion planning, settings, tuning and calibration. Not hardware-qualified. |

Get both files from the exact successful [GitHub Actions build](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/actions/workflows/open-firmware.yml). Download the matching source ZIP and keep the build information and checksums. Successful builds automatically update the tracked HEX files and BUILD-INFO.txt on main and hardware-rework independently. Check BUILD-INFO.txt before flashing; the previous build remains in place until verification and publication succeed. The source commit recorded there is the input to the build, not the subsequent generated-image commit.

## Hardware and programming

Designed for the original MKS SERVO42C with HC32L130F8UA, MT6816 encoder, OLED and Step/Dir/EN inputs. Other revisions have not been qualified.

Use an appropriate external HC32 programmer. Verify two complete 64 KiB factory reads from the exact controller, keep both backups private and establish a restore procedure before modifying flash. Do not use mass erase with these application-only images. See the [backup procedure](../docs/hardware-rework.md).

Use BRINGUP first on a secured, unloaded motor with independent power removal. See the [scope testing guide](../docs/bringup-scope.md). Inhibited register readback does not establish physical switching safety.

## Operating modes

| Mode | Operation |
| --- | --- |
| FOC | Closed-loop Step/Dir control with encoder feedback. An external motion controller generates pulses. |
| OPEN | Step/Dir operation without closed-loop position correction; encoder and electrical protections remain active. |
| UART — Position | Absolute or relative position moves using the internal planner. |
| UART — Velocity | Signed speed with acceleration and deceleration limits. |
| UART — Jog | Signed rate for a limited duration. |
| UART — Torque | Time-limited signed raw-current demand. Not qualified. |

Select and save modes in Studio with output disabled. The current development build does not automatically hold on power-up. Disabling or a fault cancels active demand; acknowledgment does not resume movement or restore a lost reference.

## Motion, settings and protection

The firmware uses 65,536 calibrated counts per motor revolution (raw encoder: 16,384 positions). Studio converts position and speed to familiar units. Current and load values are raw ADC counts and normalized percentages, not calibrated amperes.

Position moves support trapezoidal and quintic S-curve profiles. PID gains use Q12 scaling, with integral limiting, anti-windup and derivative on measurement. Drive settings include motor geometry, microsteps, direction, enable mode and current/compare limits.

EN mode in Studio: **L (0)** = active-low internal input, **H (1)** = active-high internal input, **Hold (2)** = ignore external EN. Hold starts inhibited after selection or reboot; explicit Studio Arm is still required. Studio Disable closes the gate, but Arduino EN cannot stop a motor in Hold. Use an independent power cutoff. BRINGUP remains read-only and motor-inhibited; it reports the raw EN pin and saved mode without enabling output.

Protection covers following error, stall, encoder, electrical, timing and travel faults. Monitor/warn/protect applies to configurable noncritical faults, not critical interlocks. Travel limits need a known physical reference. Software limits and serial disable are not substitutes for independent hardware stops.

Applying settings changes RAM; saving stores the active settings in flash and invalidates the mechanical reference. Keep the original board-specific encoder correction table backed up.

## BRINGUP diagnostics

Connect Studio to open the Diagnostics workspace. Rotate the shaft by hand to check the encoder; inspect raw ADC offsets, acquisition continuity, missed ticks, UART drops, PWM inhibit registers and input status. Newer development builds include ADC extrema, rail counters and the first acquisition anomaly since boot.

The OLED Menu button opens the list, Next scrolls and Enter selects the highlighted item. Menu returns; Next also cycles diagnostic pages. The pages show overview, encoder, ADC and inputs. BRINGUP cannot arm the motor, run a sweep or write configuration/calibration.

Use the built-in Studio **Testing & issue guide** for expected readings and safe measurement boundaries. Save the report before restarting; see [GitHub Issues](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues) for reporting instructions.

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

## Stock control settings and equivalents

| Factory setting | Studio equivalent |
|---|---|
| CR_OPEN / CR_vFOC / CR_UART | Operating mode OPEN / FOC / UART (position, velocity, jog, torque) |
| EN L/H/Hold | Configuration / Drive / Enable input mode |
| Microsteps and direction | Drive / Microsteps and Direction |
| Motor step angle | Drive / Motor step angle (1.8 or 0.9 degrees) |
| Current and torque | Drive / Phase current raw, Trip current raw, PWM compare limit; PID output limit |
| Protection | Protection policy and fault limits |
| Origin | Explicit reference and travel limits (automatic factory origin return not implemented) |
| Calibration | Studio sweep, inspection, Save & program calibration |
| UART baud/address | Fixed 115200, framed custom protocol; not legacy E0 addressing |
| Display sleep / stock interpolation | Not exposed as factory toggles; custom display and motion profiles |

Factory menu current uses a raw value of menu index × 200, and factory PWM torque is a separate compare cap. These are not a verified amperes conversion for the custom feedback path. Studio deliberately exposes actual raw control limits, rather than implying a calibrated amp rating. Hardware current-sense scaling must be established before adding an amp-valued current selector.

0.1.7 adds a passive full-rate BRINGUP startup benchmark and a nominal 50 us MOTOR current-loop deadline at 48 MHz (2400 cycles). FOC and closed-loop UART continue acquiring a calibrated encoder angle on every full-rate ADC interrupt; no intentional rate reduction. These are design targets, not measured performance guarantees.
