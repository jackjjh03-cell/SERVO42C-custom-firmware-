# Functionality audit

Audit scope: native Studio dashboard, UART client, mode profile editor, command dispatch, motion leases, native calibration, and the original factory control boundaries.

## Corrections

- Disable cancels the rest of a pending telemetry snapshot between requests. A previously identified guarded controller receives the actual inhibit command before redundant identity requests; output state is checked afterward.
- A failed action invalidates the cached settings baseline. Recovery starts with a full read so a partially applied settings transaction cannot leave stale editable values.
- The snapshot checks native operating mode, enable polarity, motion state and (when returned) device address.
- The firmware enforces ownership on legacy persistent configuration, mode changes, endpoint changes, reset, calibration and origin commands. Owned settings writes require inhibit, idle motion and disabled drive. Studio's guarded mode and calibration commands are retained. Standalone unowned factory behavior is unchanged.
- Local menu actions are blocked during owned finite and continuous motion.
- Mode-profile application checks that the target mode is still active before each changed value. Local profile saving is disabled during an in-flight serial operation.

Compiled and Python regressions accompany these corrections. The original current feedback, encoder lookup, position loop and calibration algorithm remain the reference.

- The native diagnostic console can issue whitelisted reads while the port remains open but ordinary telemetry is unavailable. Local mode changes discard old coordinate references and force a fresh configuration baseline.

- Native finite motion now independently validates protection, enable state, calibration/fault state and absence of saved motion before accepting the PC-owned command. The new compiled cases inject invalid readiness while the drive flag still reports enabled.

- Studio-owned microstep changes use the original persistent settings transaction even when reselecting the previous custom value. Standalone factory handling is retained. Compiled UART-to-flash tests check valid and bad-checksum requests, saved settings after reload, native pulse scale and reserved-region preservation in OPEN, FOC and UART.

- Guarded setting writes require actual PC inhibit and (on the current extension) closed PWM gates, not simply an idle UART drive. Capture reads a fresh complete configuration; temporary tuning recommendations are copied only into the active UART profile.
- Continuous velocity polling shortens the idle gap between snapshots and refuses unrelated serial operations. Uncertain feedback or a failed owned motion/enable transaction cancels renewal and queues a single Disable without retrying motion. Standalone read-only sessions are not stopped automatically.

- Studio presents connection baud/address inline and keeps native controls on their own pages. Position speed/curve/ramp are on the Dashboard; Live graphs is a shared expanded trace with real units, missing-sample gaps, native demand and ADC channels. Unsupported load and travel-limit controls are not presented in the active native workspace.

- Shared settings apply independently of mode-profile values; the existing disabled protection state is shown explicitly. A user action can preempt ordinary polling between requests, with at most one queued action. Disable/disconnect cancel that action before it can transmit. Motion commands still pass the existing native firmware admission checks.

## Next checks

After these regressions pass, measure actual serial response and lease renewal timing, verify a complete OPEN/FOC/UART mode/profile round trip, check the UI's actual direction and Hold behavior, and verify calibration/enable/disable on the bench. The current firmware has limited application flash; keep additions small and prefer PC-side improvements. The compiled model is not a measurement of electrical UART timing or motor behavior.

### Planned jog integration

Baseline: `2ec1ad72032496686feabb69169f9cf3d71f1f56` (published build after precision planner). This increment is Studio-only: planner application selects a finite-distance jog, and the Dashboard dispatches it through the same `start_increment` path as Position. The legacy timed lease remains selectable; no native command handler, motion IRQ, EN logic or factory path changed. The existing firmware accepts profiled finite motion in UART only. OPEN/FOC retain external STEP/DIR; do not bypass the mode checks or switch modes automatically. Independent RPM ramps remain design-only. GUI tests cover local application without writes and reverse finite jog versus timed lease; physical motion remains to be checked on the bench. Revert the Studio integration commit independently if needed.

### Dashboard hold and planner consolidation

Baseline `f63e7f9f582949a0211bc19f3100480f07606cf0`. Studio-only: inline Dashboard planner selects local Jog without changing controller mode or sending motion. Readback-driven Hold/Release uses existing guarded enable and verified disable commands. No automatic enable on connection, fault, lease expiry or mode change. Standalone ownership requires explicit release confirmation. Regression covers two consecutive finite jogs under one hold and release lockout. Physical holding torque and native reference behavior require bench verification. Revert this commit independently to restore the prior UI.

### Planner-to-UART packet and scheduler parity audit

Baseline `0d830e135b2df0add1b6449ec06078403eed02b8`. No firmware source changes. Default UART Jog is planned distance (10 degrees, rate 1 at session start); timed lease remains explicit. GUI regression now invokes the real FactoryClient finite-command implementation over a mock transport, checks exact A6 and FD bytes for two different graph configurations, verifies reverse/forward direction and no writes on Apply, then exercises the original timed path. A separate Linux regression compiles the same C profile module used by the firmware and compares each shaped tick against Studio's Python graph model, not just the total. Native compiled ISR/command tests and factory-control comparison remain required by CI. The graph is commanded pulse progression, not measured rotor motion; constant-rate final timing depends on original completion logic. Physical motion and tick duration still require bench validation.

### Motion input admission

Baseline `927a3aea64f6a3175fbcdf8b5c522c05fb497f58`. Local Dashboard validation checks native limits and geometry-dependent pulse quantization before jog dispatch. Invalid inputs disable direction buttons immediately; the serial worker still independently validates the native request before sending it. Regression covers zero-pulse distance and out-of-range speed, with no UART writes. No firmware source changed. Hardware-dependent operating limits remain to be established.

### Named native motion presets

Baseline `5906e5ea9a9a97d0a67147dfd77af6ff0c9f60b7`. PC-only atomic JSON library, validated against native curve/rate/ramp/distance fields; selecting a preset never writes UART. Connected geometry and quantization are rechecked on Apply, and serial admission remains unchanged. Invalid files are not silently overwritten. Added persistence/validation tests and GUI save/load regression. No firmware or native motor-control changes.

### Factory current range and closed-loop demand audit

Baseline `746ca9715505e3a1e1f91d93438fe685b02ca546`; reference `8b8e51611a0a497b6cec638fbcdfb0de16a47391` in OpenSERVO42C-Firmware-Decompilation. `commands.c` limits 0x83 to index 12; `menu.c` stores current = index*200 and half current = index*100. `motion_controller.c` uses Ma only in OPEN and adds 600 raw units for nonzero commands, so max stored Ma 2400 produces axis-A command 3000 raw. Normal FOC/UART PID retains ±8000 raw output and unchanged ADC feedback/PWM path. `current_feedback.c` derives dynamic limits from ADC supply-scale input; no verified amperes conversion. Calibration separately requests 3000 raw. Manufacturer advertises 3 A and newer V1.1.2 manual lists indices 0–15, unlike the pinned binary; raising the range without reconciling that version/scaling could produce 3600 raw. No new firmware current ceiling or increased drive command in this revision. Studio labels Ma as an OPEN setting, not a closed-loop cap; profile schema retained. Source audit guards original command/scaling and machine-code parity vectors now include all Ma indices, with explicit raw OPEN output assertions. Scope calibration, supply and motor thermal limits must precede a calibrated current limit or torque-in-amperes feature.

### Native timing evidence and passive observation

Baseline `7eb4d71a6ab66a031fa75abee82a23befd5f75b3`. Pinned upstream commands.c motion_start reloads timer index 2 at 0xFE89; board_timer_display.c configures timer with bytes {0,0,0,7,0,0,1}; peripherals.c writes the divider field at bits 6:4 and reload at +4. Counter distance to 16-bit overflow is 375. Actual PCLK/prescaler interpretation and ISR timing must be established on hardware. No timer/clock/firmware edits. Studio now timestamps the existing field 28 (WS_MOTION_POSITION low word) query at its midpoint and only estimates timing during verified owned constant-rate UART velocity, from wrap-safe signed pulse progression. Multiple consistent samples required; no automatic motion or extra polling, no conversion into executable RPM or lease limits. Estimate is cleared on mode changes, faults/link uncertainty or new connection, retained after a normal stop for review. Regression covers wrap, reverse, rate changes and irregular sampling. Independently confirm timer cadence before implementing RPM-based admission or asymmetric ramp firmware.

### Bench-confirmed RPM draft conversion

Baseline `0e690a91ff58bae4dd73220dea336bb90ba87441`. Adds an explicit operator-confirmed measured timer frequency, separate from passive estimation. Validates geometry/microsteps, 1–127 native rate and the 1000 RPM advertised ceiling for converted requests, rejects unrepresentable RPM and floors to a representable native rate. No automatic conversion, timer writes, changed firmware commands or motion. Confirmation cleared on link uncertainty/reconnect, calibration, mode and geometry changes. Native raw controls remain available because verified operational limits require hardware testing. Tests cover conversion, quantization and invalid values. Existing firmware unchanged.

### Offline independent ramp candidate

Baseline `e679a07ea9744fedc8058d5e347d4658b83d28a0`. Separate research-only C scheduler with independently selectable acceleration and deceleration exponents (0–12). Derives exact normalized sums for quantized factory-shaped ramp weights; bounded cruise calculation preserves the 127-pulse/tick limit and exact total. Equal exponents are required to reproduce the deployed symmetric scheduler pulse for pulse. No change to the released MCU scheduler, commands, flash layout or Studio admission. Sanitizer regression tests all 169 exponent pairs for each curve, four pulse counts and three rates (4056 cases), including the native max pulse count, invalid arguments and symmetric compatibility. Integration requires passing tests, then separately checking flash headroom, ISR runtime, native completion and protection on the real target. No unsupported graph controls are exposed.

### Independent-ramp target qualification (isolated)

Baseline `3ece88a9e8621c7d015c470ea8c1c919e78e0fa3`. Published application extent 30596 / 31232 bytes (636 bytes free). The normal build, comparison, exported HEX and artifact upload remain unchanged. A separate disposable target copy is patched with the research scheduler and a backward-compatible, research-only 0xA6 encoding (0x81/0x82 high byte, up/down exponent nibbles; 0x8D/0xEC capability). The original finite dispatch, motion completion, current/encoder/PWM routines and stop hooks are retained. Additional actual dispatcher/ISR tests cover asymmetric curves, both directions, invalid nibbles and active configuration refusal. The disposable image must pass the full compiled target verification and stock-machine-code parity; CI records the log, exit status and memory report separately. Qualification failure is visible but cannot block or replace the baseline release. No candidate HEX is distributed and no Studio capability is exposed until evidence has been reviewed. Native timing and hardware load validation remain outstanding.

### Bounded automatic native PID comparison

Baseline `598ed94b1752b0f9f64f4e4070ade7613ec385ae`. Independent-ramp target verification run 46925512147 succeeded, including actual compiled dispatcher/ISR, native shutdown, 192 stock machine-code comparisons and 30744-byte application extent (488 bytes remain); the released 30596-byte application is unchanged. This increment improves only the host native tuning runner: independent small Q9 perturbations, unchanged zero gains, worst directional scoring, repeated baseline and candidate, 5%/absolute improvement margin, repeatability threshold and start/return drift checks. Maximum nine short pairs; user explicitly confirms. Native RAM staging/rollback and fault/cancel abort remain in place. No automatic persistent gain application. Stored OPEN Ma range checked without treating it as a closed-loop current limit. Regression covers independently changed gains, repeat selection, directional rejection, drifting baseline/position and existing rollback/fault/cancel cases. Physical response/stability and measurement remain unverified.

### Host independent-ramp protocol and preview

Baseline 1b22454e30815e52866575a17e4a5533cfffde79. Native PID trial and all prior release checks passed in run 46926262123. Adds independent exponent support to the exact Python scheduler, optional PC-only preset deceleration field, read-only ASY1 capability discovery, and native 0xA6 extended encoding with independent recheck before transmission. Legacy 0xA6 and old saved presets remain valid; unknown capability blocks asymmetric writes. Compiled candidate/Python per-tick comparisons include both curves, extreme exponents, directions and maximum pulse counts. No firmware change or new executable UI control in this increment; the existing symmetric path continues unchanged. Target candidate remains isolated pending UI integration and physical timing review.

### Capability-gated independent ramp Studio controls

Baseline 8d9ceb03fb347c90ebe8e0d721611c035b3df8e3. Adds separate acceleration/deceleration exponent selectors to the inline planner and finite Dashboard settings. The legacy Same selection and equal exponents use unchanged command encoding. Independent drafts can be previewed/saved on the PC but Apply and native motion admission reject them unless ASY1 capability was discovered; the serial client independently rechecks capability and readback. GUI smoke exercises unsupported firmware rejection without writes, followed by mock capability discovery, exact extended A6 and signed FD payload. No released firmware changes; physical timer/ISR/load review remains required before promoting the qualified target.

### Electrical reference diagnostics and timing correction

Baseline 62138ecd1e12a2894db4d51a5e8e7a03aa75fdec. All independent-ramp Studio checks passed (46927113103). Added read-only CUR1 selectors E8–EB to the normal native sysinfo interface: signature, two original factory startup ADC offsets and supply-scale DMA sample. The existing 256-selector compiled UART/read-only regression now checks exact source offsets. No control-loop, timer, PWM, protection or torque changes. Studio explicit capture uses the recovered offset-minus-ADC polarity and factory startup offset range, rejects invalid ADC values, exposes raw counts only and includes the capture in reports. No automatic motion, settings changes or extra periodic polling. Corrected an existing defect: field 28 is optional, so its timestamp must be collected in the optional read loop; added regression for success and timeout. Electrical measurements require external calibration, and disabled ADC data may be stale. Target size and parity must pass CI before release.

### Offline current scaling worksheet

Baseline bb65dcdb71293874028be4c1f5ac7e59b09a75d8. CUR1 electrical diagnostic build passed run 46928448628 (30628/31232 application bytes, 604 remaining). Added PC-only per-channel linear fitting of externally measured signed winding current versus offset-minus-ADC counts, requiring both polarities, zero reference, distinct samples and bounded residuals. No automatic collection or matching of asynchronous measurements, no extrapolation, no application of estimated current as a limit, no firmware changes. Export retains original data and fit residuals. Physical sensor gain, sample alignment, current waveform and torque constant remain bench dependencies.

### Release / manual reposition / hold reference audit

Baseline 4ba8be51d85c405b594daa43a9b152eacf53caeb. The pinned factory control_flow.c calls reset_position_state before output gates open; the original mode_and_position.c resets the internal pulse/interpolated target to the fresh calibrated encoder angle. Command 0x30 returns the separate WS_ENCODER_ACCUMULATOR_LOW/HIGH maintained by encoder.c, including while the drive is disabled. Added actual compiled reset/refresh regressions for three shaft angles and a retained multi-turn coordinate (including a nonzero high word), alongside existing interrupt/fault shutdown checks. Studio preserves its local zero across ordinary output edges, clears stale requested target and cross-edge velocity estimates, and invalidates local zero if encoder or calibration becomes invalid. GUI mock covers manually moving while released and re-enabling. No motor-control source or compiled application behavior is changed. Physical holding transients still require hardware testing.

### Exact owned constant-rate pulse budget and shaped completion

Baseline 9004798ea33cc038badfb7a47ac4e3400128902c. Factory auxiliary_timer.c originally clips increments against WS_MOTION_POSITION, which is updated in the separate motion timer IRQ. When the latter has not consumed the previous 16-bit pulse-counter increment, the original clipping can over-emit. Preserve that original path for unowned standalone factory operation. For Studio-owned finite constant moves, initialize an explicit remaining-pulse counter from the same FD count and debit it on every auxiliary tick, including 16-bit wrap; no pulses are emitted once exhausted. Shaped moves now also wait for their complete scheduled tail before the original 50-tick completion counter starts, even if the final nonzero pulse was earlier. This changes only the already-customized UART auxiliary path and its admission bookkeeping, not commutation, ADC current regulation, encoder, PWM or native protection. Compiled dispatcher/IRQ tests deliberately withhold position consumption, check both directions and clipping, then verify completion; a sparse 1-pulse shaped move verifies the full scheduled interval. Existing factory control parity and flash size checks remain mandatory. Physical interrupt timing and mechanical response still require bench testing.

### Primary independent-ramp integration

Baseline 3a1ddc4c508d8bd109928d4266acff6cece71959. Run 46934168217 verified the combined finite-pulse correction and independent ramp candidate: application extent 30908/31232 bytes (324 bytes free), compiled dispatcher and auxiliary IRQ tests, and 192 exact stock-machine-code comparisons. Promote exactly that overlay into the ordinary generated target before compile, with mandatory verification/parity, not an optional continue-on-error job. Keep the symmetric encoding, capability discovery, native current and position control, existing protection and factory standalone path. The published manifest explicitly marks independent_ramps=true. No travel limits. Physical timing and motor response remain unverified. The previous matching symmetric-ramp package is retained in Git history at 3a1ddc4c508d8bd109928d4266acff6cece71959.

### Native tuning feedback reference and quantization

Baseline d9e9c96af58c9ef6d8ed8941d7052a4ae053bf96. Primary ASY1 build passed all four jobs in 46935351283; published application 30908 bytes with 324 remaining. Pinned mode_and_position.c rebases WS_FEEDBACK_POSITION_LOW on every enable, whereas factory command 0x30 exposes the separate multi-turn accumulator maintained while released. Tuning now reads that accumulator and uses signed 48-bit deltas for response, start/reference and return checks. Trial endpoint magnitude is calculated from actual FD pulse count and settings.c integer WS_PULSE_SCALE, including nonstandard microstep settings. The computed displacement is nominal within factory endpoint rounding, not measured response. Mismatched count or invalid feedback aborts and retains native rollback. Tests exercise both geometries, alternate microsteps, direction and accumulator wrap; no changes to firmware generation or motor-control source.

### PC profile persistence audit

Baseline 2673b86a7ea6360eec4bb99796264cb360cc0a56. Unreadable legacy restore or named-library files are no longer silently replaced by empty fallback data. Saves validate existing content and compare the loaded snapshot where available; externally changed files are rejected. Restore failure is surfaced before mode switching; named-library failure disables local library edits. Tests preserve malformed files byte-for-byte, reject conflicting disk snapshots, and verify no mode write after a stale restore snapshot. This is an optimistic snapshot check, not cross-process file locking. No firmware or control code changes.

### PID trial comparison and recommendation validity

Baseline 2673b86a7ea6360eec4bb99796264cb360cc0a56. All checks passed for the previous PC-only tuning reference correction. Retain each trial's existing sampled response in PC memory; display baseline/selected trial overlays, directional metrics and export, with time measured after command acknowledgement and raw demand distinguished from torque. Bind recommendations to native settings and calibrated feedback; invalidate on configuration or link changes and require fresh complete readback before copying a recommendation into the local editor. Check shaft drift before re-enabling for a subsequent trial. No firmware/control-loop changes, no additional movement, no automatic gain writes. Hardware response quality and sampling latency remain bench-test dependencies.

### Factory UART configuration handoff

Baseline f8069b2dce660cc6e5155e1df33cae18ffb45147. Profile protection checks passed all four jobs. Factory menu_uart_baud and menu_uart_address retain native record format and commit path; the dispatcher acknowledges using LIVE->uart_address and the newly applied baud. Allow those native setters only under the existing owned/inhibited/idle guard, reject ambiguous baud index zero, expose UAR1 capability. Host sends one setter then probes the new/old endpoint with read-only verification, never retries a persistent write; independently confirm output disabled and storage health. Actual compiled UART IRQ tests verify capability and no-change menu acknowledgement in all modes, rates and boundary addresses. Host tests model changed endpoint acknowledgement loss and rejected setter. Real USB adapter handoff and changed flash commit require bench validation. No motion/current/encoder control changes.

### Studio timing and offline flash verification

Baseline b0b8ea44918cfe4d23799cae9d38206027d6fbe9. Native command graph conversion uses the same sampled pulse schedule and independently confirmed timer frequency; stale confirmation is cleared on invalid feedback, geometry changes and conflicting timing. Tests compare nominal physical graph points to native tick points. Offline post-flash verification checks the application against the manifest and the entire reserved region against matching pre-flash backups, reports separate mismatch counts, and performs no serial/programmer writes. UART handoff generated test newline literals corrected before verification. No motor-control source edits.
