# Studio refinement checklist

Bench feedback, December 3, 2026. Keep this list current with commits and verification; no item is complete merely because code was added.

- [ ] JOG-01: Direction press/release must not resize or rearrange the motion controls. Keep layout geometry and button widths stable.
- [ ] SYS-01: System tab must scroll to every setting on a short window; scrollbar must reflect actual content height.
- [ ] SYS-02: Organize system settings into clear motor geometry, enable/protection, direction, display and communications groups. Remove repeated controls and clarify applied versus edited values.
- [ ] PID-01: Explain objective choices and remove unclear tuning terminology. Present live gains and editable Kp/Ki/Kd with units/meaning and clear apply/readback.
- [ ] PID-02: Provide readable response curves showing actual performance effects; clearly distinguish conceptual illustrations from measured trial data. Synchronize the active mode editor with the PID editor; no independent conflicting gain drafts.
- [ ] HELP-01: Verify hover help actually appears on supported widgets, including keyboard focus/accessible fallback. Test on Windows and Linux.
- [ ] PHASE-01: Remove redundant Phase feedback workspace. Put raw ADC, offsets and validity beside the corresponding live graph; retain diagnostic readouts and identify non-simultaneous samples.
- [ ] CAL-01: Simplify calibration language; diagnose reading and saving calibration, report exact controller errors and progress.
- [ ] CAL-02: Allow loading an existing same-board/same-motor calibration only with validated provenance, geometry, format and safe write/readback; preserve original flash records and never silently overwrite. Existing read-only support is not proof of write support.
- [ ] GRAPH-01: Remove redundant global View selector on the live graph workspace. Each graph has its own applicable unit, time and scaling controls; retain meaningful controls and consistent dark theme.
- [ ] PROFILE-01: All OPEN, FOC and UART editors start with a selectable default profile, without applying anything automatically. Preserve existing named profiles and mode-specific settings.
- [ ] VERIFY-01: Run Python 3.8 Windows and Linux GUI/unit tests and firmware parity/build; hardware confirmation remains separate.

Do not add repeatable motion sequences, extended session recording, or profile comparison tools.
