# Hardware rework: qualification and recovery

This branch is experimental. Do not treat a passing native or ARM build as hardware qualification. The previous controller reported real ADC rail readings during calibration; whether the power stage, feedback circuit, firmware timing, motor setup or a combination caused that remains unresolved. Establish a working factory baseline on the replacement controller before changing its firmware.

## Factory comparison

Reference: reconstructed SERVO42C V1.1.3 firmware, OpenSERVO42C-Firmware-Decompilation, open-firmware branch. The reconstruction is a behavioral reference, not an independently verified vendor source release.

| Area | Factory reference | Rework approach |
|---|---|---|
| ADC / DMA | Three injected conversions; scale then two winding-feedback channels; timer 0 trigger, DMA completion interrupt | Retain verified channel order and current signs; rail or invalid conversion must inhibit output |
| PWM | Period 1200, center-aligned timer mode 3, compare mode 7, master/slave synchronization; compare 1200 inactive | Retain register mapping and verify actual waveforms; register equality alone cannot establish switching safety |
| Current control | Q14 phase transforms, Q11 current gain; calibration temporarily uses gain 286 | Preserve transform convention and bound calibration gain to 286 without increasing current/compare/trip settings |
| Startup | Energized phase feedback check using fixed compares and averaged ADC response | Do not reproduce an unqualified energized startup sequence; establish independent physical evidence first |
| Interrupts | Dedicated current/position timing; differing priorities and explicit SPI/DMA exclusion | Reduce avoidable SPI reads in OPEN and shorten protocol CRC; real current-loop deadline margin still needs measurement |
| Calibration | Bidirectional mechanical sweep and board-specific encoder LUT | Preserve board-specific data, validate structure and invalidate on geometry change; do not transplant another unit's LUT |
| Position PID | Factory coefficients and scaling tied to its control timing | Do not copy raw gains into a different Q format and loop period; qualify stability before tuning |
| Operating modes | FOC, OPEN, UART | Three primary selections; UART position, velocity, jog, torque submodes. OPEN still requires valid encoder calibration/reference for protection; L/H use external EN; optional Hold ignores EN but requires explicit arm and an independent power stop |
| Power-on | Automatic holding according to mode/enable | Temporarily disabled in this branch. Restore only after measured safe behavior |

## Replacement controller: first use stock firmware

1. Record board revision, motor model and nameplate current, voltage and power-supply current limit. Use an unloaded, secured motor and independent power removal. Verify coil pairs with an unpowered meter.
2. Keep the factory application and settings installed. Test idle holding, a short low-speed step in each direction, disable behavior, and stock UART if available. Record jitter, temperature and observed supply current.
3. Make two independent full 64 KiB flash reads using the appropriate HC32 programmer. Keep both private. Do not use a different board's dump or mass-erase to install an application-only HEX. The stock application can occupy the custom settings region at 0x7600–0x79ff.
4. From the repository directory, run:

       python tools/inspect_factory_backup.py backup1.hex --compare backup2.hex

   Require matching reads and keep untouched originals. A plausible vector or LUT is not a physical safety certification. Verify the programmer's documented recovery procedure before any custom installation.
5. Establish which oscilloscope/probes are available and identify safe ground-referenced low-voltage measurement points. Do not clip a grounded scope probe onto a motor terminal, switching node or floating supply. Bridge measurements require suitable rated differential/isolated equipment; current measurement requires suitable current instrumentation. Do not assume a handheld scope is isolated under all connections.

## Custom firmware qualification order

- Begin with the BRINGUP diagnostic build only, output inhibited. Check manual encoder movement, angle validity, idle ADC offsets, sample rate, input enable state, errors and communication reliability. Compare with the factory baseline.
- Review the measured electrical behavior before any energized custom test. A known-good power stage and feedback circuit must be demonstrated. Verify PWM polarity, synchronization, duty/feedback and timing under controlled conditions using suitable equipment. The old 1 ms timing alarm is not proof that a PWM deadline was met.
- Only after this review: qualify bounded OPEN movement, then FOC hold/motion, then UART functions, followed by stability, protection response and repeatable calibration. Abort at the first unexpected electrical, timing or motion fault; do not raise limits or suppress faults to finish the test.
- Later qualify automatic holding and power-cycle/re-enable behavior; torque operation and gain search require further controlled testing.

## Build provenance

Use the workflow artifact attached to the exact hardware-rework commit after successful CI. The tracked HEX files inherited from main are not this branch's new builds. Do not flash them to test the rework. Both images remain experimental; a software build is not a recommendation to energize the motor image.

Mode persistence adds a version-3 custom settings record for non-default modes. Prior records remain readable by the rework firmware. Old applications may ignore version-3 records. Restore the exact board's complete original backup for stock recovery instead of assuming application-only downgrade restores its data.

## Scope-assisted diagnostic testing

See [BRINGUP scope and capture procedure](bringup-scope.md) for passive measurement comparisons and Studio exports. BRINGUP does not generate energized test PWM or write arbitrary registers.

0.1.7 preserves the factory full-rate FOC SPI/angle/current loop, with direct target SPI transactions and parity/magnet checks. MOTOR now checks the nominal 20 kHz execution deadline instead of a 1 ms current ISR limit; position and command timing still use 1 ms. Full-rate timing resets on explicit arm/sweep. Equal-priority ISR and serialized command interference, actual rate and measured energized margin remain physical qualification requirements. BRINGUP startup benchmark never writes calculated compares.

0.1.8: SAVE_SETTINGS rejection in 0.1.7 with only encoder fault, output inhibited and Hold applied in RAM prompted flash adapter review. Correct register semantics (SLOCK at +0x30, IFR +0x24, ICLR +0x28), restore factory program mode-before-unlock ordering, record failure stage/address/expected/actual and flash registers. No relaxation of EN, current or calibration protections. The actual physical save failure remains unconfirmed until the new build is tested. Opcode 58 is read-only. Stage 9 is a preflight bitmask; stage 10 means settings record validation or readback, not a specific flash-peripheral failure.

## 0.1.9 — current-layout commissioning audit

Keep the custom 0x7600/0x7800 settings slots and 0x8000–0xffff LUT. No stock restoration is needed solely to update from 0.1.7/0.1.8 with a non-mass-erasing programmer. Preserve the board backup. The alternative factory-core application has a different layout and is not the next MOTOR build.

- Factory `flash_driver.c` / `boot_services.c`: same key, operation 2 byte erase, operation 1 halfword program and scale-12 timing table. HC32L13x reference manual §11.6.2 lists PC-address erase/write protection. The exact physical opcode-27 failure remains unproven. Move the initiating store/poll stubs into initialized SRAM to avoid linker placement dependence; verify their linked addresses. Quiesce ADC and DMA before timing setup; restore acquisition even after timing failure. Do not change settings addresses or calibration journal requirements.
- Factory `startup_prepare.c` / `clock_adc_config.c`: clear DMA channel enable before reconfiguring destination and after stop; test that address writes are never made with ENS set. Retain timer, ADC channel order and Q14 current transforms. Active cadence and physical electrical behavior remain unverified.
- Factory `calibration_work.c`: gain 286, phase increments 128, 50 ms settling, initial 1200 ms settling. Fallback current-loop gain now 286 instead of synthetic 2048; saved settings are not silently changed. Calibration stays within selected raw current and existing hard protection; factory 3000 is not adopted because safe physical equivalence is not established.
- Studio prechecks while inhibited and releases only for explicit, fresh-checked start. Restore inhibit on rejected start or completed/aborted sweep. No settings save needed to start a sweep; settings and dirty records required before LUT writes. Correct reboot-before-calibration wording. Diagnostic snapshot uses live compares instead of uninitialized cached zeros before first gate open.
- Regression: blank settings + invalid LUT -> encoder-only fault -> save Hold -> journal/program all 16,384 LUT entries -> reboot -> healthy feedback -> explicit ARM -> signed holding demand and non-inactive PWM compares -> STEP input -> disable. Mocked registers/encoder/ADC, not a plant simulation or bench proof. The physical current-sense excursion while disabled is unresolved; do not raise the hard trip or remove it.

### Studio calibration entry point

Start calibration is available when connected to MOTOR and no other calibration/upload is active, even when the previous readiness snapshot is stale or blocked. A confirmed click runs the live inhibited preflight, releases EN only when permitted, and never sends CAL_START if any current hardware requirement fails. No persistence prerequisite for the sweep. Alternatively, Import factory backup extracts only the 32 KiB LUT from a complete original same-board/same-motor backup. Valid markers, monotonic winding, active factory record and matching geometry are required. User must confirm physical pairing; structure cannot prove alignment. Save & program calibration uses existing verified storage/journal transaction. No stock restore or foreign LUT is required. The public decompilation tree does not include a complete board calibration backup. Physical operation remains unverified.

### 0.1.11 — focused recovery and Studio comparison

The missing-LUT fault no longer prevents explicit acknowledgment of a recovered timing fault. `os_run_ack` preserves encoder/position interlocks and requires the existing idle consecutive-tick/ADC healthy dwell, no pending fault, inactive EN and closed gate. An interrupted tick resets dwell. This is not automatic timing-fault clearing or a relaxation of active timing/current protection. The prior measured electrical excursion's analog cause and physical flash persistence remain unverified. The added host views and readbacks do not change motion, calibration current, or register configuration. See [factory parity audit](factory-parity-audit.md).
