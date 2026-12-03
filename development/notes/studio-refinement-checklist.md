# Studio refinement checklist

Bench feedback, December 3, 2026. Keep this list current with commits and verification; no item is complete merely because code was added.

- [x] JOG-01: Direction press/release must not resize or rearrange the motion controls. Keep layout geometry and button widths stable.
- [x] SYS-01: System tab must scroll to every setting on a short window; scrollbar must reflect actual content height.
- [x] SYS-02: Organize system settings into clear motor geometry, enable/protection, direction, display and communications groups. Remove repeated controls and clarify applied versus edited values.
- [x] PID-01: Explain objective choices and remove unclear tuning terminology. Present live gains and editable Kp/Ki/Kd with units/meaning and clear apply/readback.
- [x] PID-02: Provide readable response curves showing actual performance effects; clearly distinguish conceptual illustrations from measured trial data. Synchronize the active mode editor with the PID editor; no independent conflicting gain drafts.
- [x] HELP-01: Verify hover help actually appears on supported widgets, including keyboard focus/accessible fallback. Test on Windows and Linux.
- [x] PHASE-01: Remove redundant Phase feedback workspace. Put raw ADC, offsets and validity beside the corresponding live graph; retain diagnostic readouts and identify non-simultaneous samples.
- [x] CAL-01: Simplify calibration language; diagnose reading and saving calibration, report exact controller errors and progress.
- [x] CAL-02: Allow loading an existing same-board/same-motor calibration only with validated provenance, geometry, format and safe write/readback; preserve original flash records and never silently overwrite. Existing read-only support is not proof of write support.
- [x] GRAPH-01: Remove redundant global View selector on the live graph workspace. Each graph has its own applicable unit, time and scaling controls; retain meaningful controls and consistent dark theme.
- [x] PROFILE-01: All OPEN, FOC and UART editors start with a selectable default profile, without applying anything automatically. Preserve existing named profiles and mode-specific settings.
- [x] VERIFY-01: Run Python 3.8 Windows and Linux GUI/unit tests and firmware parity/build; hardware confirmation remains separate.

Do not add repeatable motion sequences, extended session recording, or profile comparison tools.

## Implementation and verification notes

- JOG/SYS/HELP/GRAPH/PHASE/PID: layout, hover, graph and profile regression suites passed on Linux and Windows in workflow 47088717048. The short-window test reproduced the System scrollbar error: the System callback captured the loop variables later reused by the UART tab. Capture the actual System widgets.
- CAL-01: read-only retrieval supports an idle UART hold. Negative calibration read responses report the failed record or condition; transport failures remain communication errors. Physical readback is still to be verified.
- CAL-02: portable JSON archive with assembly label, geometry, 200 validated knots and checksum implemented; inspect is read-only. Controller restore now uses bounded RAM staging, sequential acknowledgement, staged readback, geometry and gate admission, explicit commit and the original LUT generator. Assembly identity is operator-confirmed, not automatically inferred. Compiled NOR-model tests cover invalid records, cancellation, complete writes and interrupted-commit marker ordering; physical restore remains to be verified.
- PID graphs use measured responses and a target line; do not simulate unverified motor dynamics or present predicted tuning outcomes as measurements.
- VERIFY-01: Integrated firmware and Studio verification passed in workflow 47097338879, including the calibration restore tests. Subsequent changes must pass the same publication workflow. Physical motor operation and calibration restoration are not verified by host tests.
