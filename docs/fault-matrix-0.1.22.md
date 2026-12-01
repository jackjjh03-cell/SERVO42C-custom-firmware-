# Fault condition audit — 0.1.22 development

This audit covers all seven custom fault bits. It does not establish target hardware operation. Factory `current_feedback.c` startup_adc_irq uses a power-wait state below ADC scale 745 and current_control_update resets compares at the same threshold. Previously our os_run_adc latched electrical fault 16 for low scale even when gate closed and motor inactive. Logic-only supply therefore could require a needless fault acknowledgement. New logic treats only this low-supply condition as an inhibited wait, with adc_good false and healthy dwell reset. Channel validity, DMA validity, offsets and measured trip limit are still checked at low scale; a failure still trips. Active drive and powered calibration retain the low-supply trip. Nothing authorizes normal arm without healthy supply and calibration.

| Bit | Condition | Review |
|---|---|---|
| 1 | Stall | Separate from following error, dwell and monitor/warn/protect regression |
| 2 | Following error | Separate dwell and policy regression |
| 4 | Travel | Enabled travel limits trip irrespective of policy; reference remains lost after acknowledgement |
| 8 | Encoder | 0.1.21 separates missing LUT with healthy raw sensor from hardware failure; active feedback loss still trips |
| 16 | Electrical | Correct idle supply-wait classification; rail, invalid DMA, excessive measured current and active undervoltage still trip |
| 32 | Timing | Missing ADC completion, missed position ticks, current backlog/deadline and ambiguous step-count protections retained; physical execution margin not established |
| 64 | Reference | Position, velocity, jog, torque and OPEN require reference; loss trips, acknowledgment does not restore reference |

Local 42/42 CTest groups passed, including new isolated and combined fault tests and logic-only supply/recovery/active-drop tests. Local linked MOTOR image 30072 of 30208 bytes; static RAM 3544, stack reservation 2048. Linked flash unlock verifier passed. No hardware test performed. Earlier 4095 dual-rail incident and physical flash admission remain unresolved; do not equate the low-supply false-trip correction with solving either. No current threshold raised and no active protection disabled.
