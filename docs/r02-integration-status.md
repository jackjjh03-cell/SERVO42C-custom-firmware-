# R02 integration status

The exact previously calibrated R02 remains frozen at 41fb67ea5d99c4db4c120f606cdfae265eb1f674. This candidate applies extensions to that source, not the independent MOTOR runtime. Travel limits are intentionally excluded. Native startup sequence, current/position regulation, encoder calibration and persistent layout are preserved. The original 1280 Q14 sine entries are expanded once into RAM before hardware startup; the compiled reset model checks every byte by SHA256. Current-loop accesses and mathematics are unchanged.

New controller commands: 8E/5 queues native calibration; F1 state, F5 progress, F6 hardware gate flags (SysInfo selectors), ED capability signature 52303232; A0 lease in native ticks (1–2000), F6 leased velocity, AA experimental signed raw torque demand (±1000), AB calibration knot read (0–199). Lease expiry closes native gates. No motion renews automatically after reconnect. Initial calibration before UART starts remains local. Torque physical output, calibration timing, IRQ timing and physical motor response remain unverified. A full same-board R02 backup and independent power cutoff are essential.

Local compiled regression: 30,008/31,232 bytes, 1,224 bytes remaining. Native current/position differential matches 192 comparisons against the previous factory-derived candidate (synthetic calibrated LUT). Native extended GUI smoke and unit tests pass locally; GitHub workflow independently builds and tests the exact commit before publication. The source archives and build reports are provided with the matching package. A modeled pass is not proof of physical operation.

## Follow-up release gate

The follow-up source removes timer-gate writes from active velocity renewal, revokes prior lease authorization on stop, rejects leased motion without native protection, and clears raw torque on abort. Active compiled torque regression vectors and a Studio rejected-renewal test are included. These changes are not evidence of a new qualified binary until the matching workflow completes. Use only the matched firmware/Studio artifact and manifest, not an older published HEX with development source. Physical torque, timing, and complete motor commissioning remain unverified.


## Factory source preservation policy

The optional stricter stored-calibration acceptance algorithm was removed deliberately. It passed synthetic tests but was not validated against the real board's existing factory calibration and would unnecessarily change the proven native loader. The original encoder.c, native LUT lookup and stored calibration acceptance behavior are retained. Existing native sweep preflight and verified storage/shutdown checks remain; no new calibration format is introduced.

Every primary build compares the actual generated C and header source against the pinned, untouched R02 checkout. Only explicitly documented integration boundaries may differ (ignoring compiler-only boundary annotations). The native motion controller must match the original after removing the exact raw-torque extension hooks. Current feedback, motor math, encoder lookup, native startup preparation, hardware timer/clock initialization, arithmetic and low-level flash implementations are protected. The source audit and the compiled stock-control parity report are included with the matching package. Do not rewrite the factory core to add UI or protocol functionality. The exact sine table is still expanded into RAM once at reset for flash capacity; this is a storage change, not new sine math. Physical timing, current and motor operation remain unverified.

## Controller menu

Keep the existing compact three-line OLED and native Next/Enter/Menu navigation. The first item of both the regular menu and the initial calibration menu is displayed as Calibrate instead of Cal; it dispatches to the original factory callback. Each OLED row has its own terminator. The native menu table, sweep, startup/calibration math, and existing PC-inhibit/fault guards are unchanged. Studio retains its existing Calibration page.

Studio disconnect now prioritizes any explicitly queued Disable and, for a known PC-owned active session, requests confirmation to disable before closing the port. Failed shutdown confirmation keeps the connection open. Standalone read-only sessions are not automatically taken over. The normal UI layout and native protocol are unchanged.

Native Studio Diagnostics now exposes a read-only R02 serial console with bounded raw TX/RX/error history, manual diagnostic selectors and copy/save. All mutating commands remain in the existing verified controls. Reconnect follows the same confirmed shutdown path as disconnect, and cached readings are cleared on a new serial session. No firmware control code changed in this revision. See studio/README.md for exact native feature coverage and exclusions.

Native offline recovery preparation replaces the generic MOTOR recovery action in the disconnected Studio calibration page. It requires two identical complete independent same-board reads, verifies application hashes against the matched manifest, recognizes only the exact stock reference/calibrated baseline/current application, preserves all reserved bytes and round-trips the resulting private full HEX. No programming or new controller code; native saved startup behavior is not altered.

The complete calibration regression now executes the actual compiled factory calibration entry with scripted encoder means and flash-commit boundary. It checks forward/reverse phase order at both motor geometries, native wrap averaging, local and remote invocation, temporary settings restoration and cancelled/invalid sweeps. Physical encoder response and actual flash timing remain hardware checks. Two native model boundaries are retained with compiler-only annotations; the original algorithm is not rewritten.

Studio connection recovery now permits closing an unresponsive serial session only after an explicit independent-motor-power-removal confirmation; normal shutdown still requires native readback. Settings batches observe the Disable cancellation event between verified writes, so no subsequent setting is transmitted after cancellation. A partially applied batch is reported honestly, with no rollback/retry assumed. This does not alter the factory motor-control implementation.

Calibration table readback now returns only the original factory-format committed flash knots, never the in-progress RAM scratch array. The firmware rejects readback on calibration/storage/encoder faults or invalid factory markers. Studio checks the native state before and after a full table read, discards invalid cached graphs, and discards ordinary telemetry if calibration begins during a snapshot. The original calibration routine, interpolation, LUT writer, loader, phase stepping and flash layout are not changed by this revision.

Studio connection recovery: explicit frame-level errors, native UART turnaround margin, bounded initial read-only retries, retained failed-session report, and full settings reload after recovery. No firmware modifications; no automatic write retries. Hardware serial result still needs confirmation.

UART recovery: restricted factory menus now reuse the normal native UART baud/address descriptors and callbacks, with no table expansion. Normal startup maps saved zero baud to 115200; other saved baud/address values are retained. Studio no longer rejects connection on a numeric ABI mismatch; it uses the rework capability signature and validated native state to enable operations, otherwise read-only.

Studio mode separation: actual OPEN/FOC/UART selection and independent UART movement selector; per-mode tuning/current profiles are stored on the PC and restored only during explicit inhibited Studio mode changes. Factory calibration flash and shared settings layout remain unchanged.
