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
| PWM inhibit | Confirmed low-voltage ground-referenced logic points only | Compare readback 1200, both gate-enable bits clear; physical logic level depends on circuit, must be checked separately |

Use the same confirmed measurement points, probe settings and supply conditions for stock and BRINGUP where possible. A factory energized waveform comparison is a separate supervised qualification step requiring suitable instruments; do not proceed based on this guide alone.

## Repeatable STEP/DIR tests

Use the [SERVO42C Bench Tester](../tools/SERVO42C_Bench_Tester/) with an Arduino Uno and compatible CNC Shield to generate repeatable STEP/DIR test signals. Verify the disconnected signal timing and the physical EN interface first. The companion PC application records generated pulse counts, test observations and selected attachments; it does not measure actual motor motion or current. Use stock firmware or a hardware-qualified motor build for energized tests only. BRINGUP tests must remain output-inhibited.

## Correlating photos and data

In Studio connect to BRINGUP. Copy or save the full diagnostic report. Use Capture 5 s bench CSV while making one controlled observation (e.g. slowly turn the shaft or change an existing EN input). The capture records host request/reply elapsed times and device tick, ADC counters/values, encoder, pulse count and flags. It is a host-rate snapshot log, not a PWM-rate trace or precisely synchronized scope capture.

The report retains ADC extrema and counts, PWM inhibit readback and the first unusual DMA/ADC event since boot. Event bits: 1 DMA failure, 2 invalid-width result, 4 scale below 745 raw counts, 8 slot1 rail, 16 slot2 rail. These are raw codes, not calibrated supply volts or winding current. Failed DMA transfers do not provide valid raw ADC values.

For each scope photo record stock/BRINGUP image, controller revision, identified signal, ground reference, coupling, probe attenuation (scope setting matches probe), volts/div, time/div, trigger and whether the shaft or inputs were moving. Include report and CSV from the same session; do not reboot before collecting anomaly information. A zero anomaly count cannot prove energized operation is safe.

Stop if unexpected output, heat, current, rail readings or communication loss occurs. No PWM test pulses, new GPIO assignments or power-stage enable are introduced by this diagnostic feature.

## 0.1.6 acquisition scheduling

The previous diagnostic foreground loop missed approximately 5% of encoder/position ticks during blocking OLED page writes (ADC interrupt acquisition remained at 1 kHz). The new diagnostic position snapshot is owned by SysTick, with ADC completion at equal priority and foreground consumers taking bounded serialized snapshots. Missing conversions or an already pending next tick increment the diagnostic missed-window counter. This counter is not a cycle-accurate profiler; verify the rate and missed-window count on hardware. MOTOR continues using interrupt-owned position/current processing. No motor output is authorized by BRINGUP.

## 0.1.7 passive full-rate benchmark

After 100 controller ms, BRINGUP leaves PWM-triggered DMA running for a 1000-tick window, reads the encoder on each completion and computes a shadow current vector/compare set without writing the compare registers or enabling either gate. If the LUT is absent, a raw-angle proxy is used solely for timing. It then returns to 1 kHz idle acquisition. Studio's full report displays IRQ count, successful encoder and shadow-math counts, observed peak cycles, nominal 20 kHz deadline misses, and DMA backlogs. This is a controller-time measurement (coalesced ticks can undercount elapsed time) and excludes actual gate-write latency; it does not certify energized operation. The nominal target is 20,000 completions/s and 2400 core cycles at 48 MHz. Any rate mismatch, errors or deadline misses need investigation before MOTOR use.
