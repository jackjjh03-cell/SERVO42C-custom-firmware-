# Firmware build tools

OpenSERVO42C uses the recovered factory firmware as its source base. The scripts in this directory add Studio communication, motion profiles, calibration controls, output protection and the OLED interface while retaining the factory encoder, position and current control routines.

## Source

The build uses [OpenSERVO42C-Firmware-Decompilation](https://github.com/jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation) at commit `8b8e51611a0a497b6cec638fbcdfb0de16a47391`.

The pinned source and the integration scripts in this repository together define the application. The generated C source is included in the firmware build artifacts so it can also be inspected directly.

## Building

The [GitHub Actions workflow](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/blob/main/.github/workflows/factory-core.yml) contains the complete build commands, source revision and toolchain requirements. It uses the pinned LLVM/Clang 17 toolchain, CMake, Ninja and Python 3.

The workflow:

1. Reconstructs and checks the original application against the factory assembly reference.
2. Builds the reference implementation.
3. Applies the Studio interface, motion scheduler, calibration and OLED changes to the pinned source.
4. Applies firmware memory optimizations, grouped UART telemetry and calibration archive restoration.
5. Builds the application using boundary link-time optimization.
6. Checks the factory source changes, application layout, UART handling, settings persistence, calibration, motion and output protection.
7. Compares the compiled current and position interrupt routines with the stock reference.
8. Runs the Studio regression tests on Linux and Windows.

The sine lookup table is stored as packed two-bit second differences for one quarter of the waveform and expanded into RAM at startup. The reconstructed table retains every original value. The compact settings transfer and constant blank-record defaults preserve the original record fields, access widths, default values and reserved bytes. This makes space for validated calibration staging and commitment without changing the application boundary. Memory reports are included in the build output; consult BUILD.json for the current remaining space.

The compiled candidate tests check the modeled stack pointer against the linked `__stack_floor`, which includes the added static variables below the stack. A boundary test exercises the first permitted address and a one-word overlap. Peak stack usage with real interrupt preemption is measured separately on the bench.

## Build outputs

The application HEX and build manifest are published in [firmware](../../firmware/) when the verification workflow succeeds.

The Actions artifacts contain the matching firmware and Studio package, generated source archive, linker map, build report and factory-control comparison logs. The manifest identifies the original source revision, integration commit, application checksum, HEX checksum and memory usage.

The application is limited to addresses `0x0000–0x79FF`. Identity, settings, calibration knots and the encoder lookup table remain in their original reserved regions. See the [firmware guide](../../firmware/README.md) before programming a controller.

### Startup recovery

UART diagnostic reads become available before the startup ADC and encoder checks finish. Field 39 carries bit 7 during startup, with the startup stage in the lower bits. Commands that change motor state or configuration are locked until initialization finishes.

A commissioned unit with surviving calibration markers and an erased settings page enters the storage-fault state. The original single-page journal can lose its settings during a cut at rollover. Recovery firmware keeps the unit available for diagnostics and inhibits ordinary drive operation in this case.

An initial settings commit failure follows the same diagnostic storage-fault path. Factory Restore stages the original defaults and commits through the journal. With a free slot, a cut before the validity halfword leaves the previous record usable. The OLED and native UART only confirm Restore after a successful commit.

An erased journal on a previously used OPEN controller can be indistinguishable from a fresh controller if neither has calibration data. Both cases now wait for a debounced release, press and release of the onboard Enter button before running the factory phase test. The OLED prompts for setup and UART reports startup stage 6. A usable settings record skips the confirmation in OPEN, FOC and UART. Byte-identical OLED messages share flash storage to fit the prompt without changing any existing display text.

Before loading a marked calibration, the firmware checks the knot sequence and verifies the lookup entries against factory interpolation. A shared knot can differ by one count because of the factory's signed rounding on one-count reverse intervals. The original lookup remains in place for motor operation.

UART rejects bytes with a framing or parity error and expires partial frames after an idle gap. The otherwise unused physical TIM2 counts the gap at PCLK/256 with its output and interrupt disabled. The compiled tests cover receive recovery and complete foreign-address frames. Electrical multidrop operation remains a bench test. [HC32L13x reference manual, sections 14.4 and 21.4](https://oss-nc-beijing-2.cecloudcs.com/doc-rm/RM_HC32L13xSeriesReferenceManual_Rev2.50.pdf)

## Studio runtime modules

The following libraries are located in `studio/core/` and are used by Studio at runtime.

| Module | Purpose |
| --- | --- |
| `factory_studio.py` | Serial transport, native UART commands, controller configuration and motion admission |
| `factory_motion.py` | Motor geometry, pulse conversion and finite movement calculations |
| `factory_tuning.py` | Quick and thorough temporary PID trials, unchanged-gain performance tests, response measurements and gain recommendations |

Studio uses these modules directly. Native diagnostic reads use the factory 0x8D selector interface with additional status and capability selectors. Setting writes require output inhibit and controller readback; failed writes are not automatically repeated.

## Motion scheduler

The native finite-movement scheduler supports constant-speed, trapezoidal and S-curve profiles, including independent acceleration and deceleration. Studio checks the controller's profile capabilities before configuring a move. The scheduler uses native pulse counts and timer ticks; conversion to physical time and speed requires confirmed timer timing.

Continuous rotation and raw torque commands use finite authorization leases. A normal stop of owned velocity or hold-to-jog motion retains the position loop. Expired leases and protective shutdown use the inhibit path. Software travel limits are not enabled in the application.

[Project home](../../README.md) · [Firmware](../../firmware/README.md) · [Studio](../../studio/README.md)
