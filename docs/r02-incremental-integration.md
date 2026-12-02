# R02 incremental integration

The exact working application and source are frozen at 41fb67ea5d99c4db4c120f606cdfae265eb1f674. This is a tested boot/calibration baseline, not a qualified production release.

1. Establish native UART identification and telemetry in the original full Studio dashboard. No firmware edits for this stage.
2. Native mode selection, inhibited configuration/readback, and finite position commands on the existing protocol.
3. Native calibration from Studio, using the existing factory sweep and flash routines; add asynchronous admission/status only after stage 2.
4. Add motion features incrementally (velocity, timed jog, torque, motion profiles), then tuning, full diagnostics and OLED changes. Every addition must reuse native hardware/ISR paths. Preserve all original Studio pages and feature code; explicitly mark capabilities not yet implemented on R02.
5. Travel limits are the only optional removal if flash is exhausted. Existing reference build does not include them.

For each firmware change: compare source against the pinned baseline, build with pinned compiler, execute startup and control-loop parity tests, check reserved boundaries, publish a separate candidate, and require a physical checkpoint before treating that candidate as the new baseline. Do not replace the known-good binary or switch the controller to the independent MOTOR runtime.

Known evidence: R02 boots and calibrates; independent MOTOR 0.1.32 connects briefly then loses link. Cause of independent failure is unconfirmed; no further runtime patches to that architecture.
