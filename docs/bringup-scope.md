# BRINGUP scope and capture procedure

Start with the exact replacement controller's verified stock firmware and full private backup. Use an unloaded secured motor and an independent power disconnect. Do not use a machine axis. BRINGUP is application-only and intentionally inhibits motor output. Confirm this physically before relying on it.

## Measurement equipment and boundaries

A handheld single-channel scope is adequate for sequential low-voltage checks. A logic analyzer is useful for confirmed voltage-compatible digital signals (SPI, UART and STEP/DIR). A scope is needed for analog levels, ripple and ringing. Verify each test point against the actual PCB revision, schematic and unpowered continuity before attaching a probe; do not guess pads. Use the scope's specified input/probe limits. Battery operation alone does not guarantee isolation, especially with USB or charging attached. Connect a conventional ground clip only to confirmed circuit ground with compatible grounding. Do not probe motor terminals, bridge switching nodes or high-side gates with this setup. Differential/high-side and actual current measurements require suitable rated instrumentation.

## Passive comparison sequence

| Test | Observe | Expected / record |
| --- | --- | --- |
| MCU logic rail | Confirmed 3.3 V rail to logic ground; DC coupling | Approximately nominal rail, no obvious dips; record actual voltage and ripple separately |
| Encoder SPI | Confirmed SCK, CS and data signals; logic analyzer if compatible | Repeatable transactions while idle; note burst interval, clock rate and raw angle validity |
| Manual shaft movement | Studio raw encoder and scope/logic trace | Angle changes smoothly, wraps; encoder errors should not increase |
| Current feedback A/B | Confirmed ground-referenced SensorA/B analog outputs with motor disabled | Stable idle levels; record both voltages and ADC offsets; don't infer amperes without calibration |
| UART | Confirmed logic-level TX/RX, matching adapter levels | 115200 baud in BRINGUP; request and reply activity, no repeated dropped bytes |
| STEP/DIR/EN | Existing controller's compatible input wiring only | Counter and physical EN state track known inputs; no motor movement in BRINGUP |
| PWM inhibit | Confirmed low-voltage ground-referenced logic points only | Expected firmware compare value is 1200 and both gate-enable bits are clear; main does not expose this register snapshot. Physical inactive levels depend on the circuit |

Use the same confirmed measurement points, probe settings and supply conditions for stock and BRINGUP where possible. A factory energized waveform comparison is a separate supervised qualification step requiring suitable instruments; do not proceed based on this guide alone.

## Correlating photos and data

In Studio connect to BRINGUP, open Advanced → Diagnostics and copy the full report into a text file. Repeat after one controlled observation, such as slowly turning the shaft or changing an existing EN input. Record the controller tick and scope settings. Main does not include the newer BRINGUP CSV capture.

The report includes ADC readings, offsets, acquisition counters, encoder status and acquisition registers. Scale below 745 raw counts or a current-feedback channel at 0 or 4095 is unexpected. Raw codes are not calibrated supply volts or winding current.

For each scope photo record stock/BRINGUP image, controller revision, identified signal, ground reference, coupling, probe attenuation (scope setting matches probe), volts/div, time/div, trigger and whether the shaft or inputs were moving. Include reports from the same session; do not reboot before collecting error information. A clean report cannot prove energized operation is safe.

Stop if unexpected output, heat, current, rail readings or communication loss occurs. No PWM test pulses, new GPIO assignments or power-stage enable are introduced by this diagnostic feature.
