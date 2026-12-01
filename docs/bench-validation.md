# First powered bench test

## Before motor power
Record PCB revision, supply voltage, motor nameplate current, supply current limit and test equipment. Back up the original complete flash privately, verify readback, and establish a proven restore method. The development image must not overwrite board identity or encoder calibration unless an explicit calibration procedure is requested. Use an unloaded secured motor, not a machine axis or gravity load.

Review the original PWM initialization, phase compare writes and disable sequence against the schematic and reference manual. Verify the physical inactive gate/input levels and how the bridge behaves on reset, not merely that PWM compare values equal 1200. Use a power-stage-unpowered check where possible without backfeeding the board or energizing it through an unsupported rail. Confirm the actual PWM timing, polarity and gate-driver input behavior. If using an oscilloscope on switching nodes or high-side gates, use appropriately rated differential/isolated probing; do not attach an earth-grounded probe clip to a floating switching node. If the necessary equipment is unavailable, document that limitation; motor movement alone does not establish safe switching.

## First powered run
Use a current-limited supply within the board's documented range, conservative motor current, short test movements and independent power disconnect. Monitor supply current and temperature, and stop on unexpected behavior. A bench supply current limit does not necessarily prevent brief bridge shoot-through or regenerative voltage spikes.

| Test | Expected |
|---|---|
| Power up with drive disabled | No unexpected motor torque or movement |
| Enable with target initialized to feedback | Holding torque, no jump |
| Disable while stationary | Output inhibited and holding torque removed |
| Small low-speed moves both directions | Correct direction, feedback and bounded demand |
| Disable during small move | Output inhibited, pending motion cancelled |
| Inject a software fault through a test-only path | Shutdown and latched status, even with continued external step commands |
| Acknowledge while disabled | No automatic movement; position validity checked |
| Reset while disabled | Inactive outputs, no restart of previous motion |

Record scope traces where possible, actual current, fault codes, maximum ISR execution time, stack watermark, and unexpected behavior. Test noncritical protections with synthetic signals or deliberately low warning thresholds before considering any mechanical load tests. Do not deliberately crash or hard-stall the motor at full current, short outputs or inject dangerous electrical faults.

Physical PWM/current control should be included in the first motor-capable test build once the source-level hardware audit is complete, with ordinary enable and conservative commissioning limits. It should not require users to bypass a hidden validation flag. A successful controlled bench test is needed before advertising the build as working on hardware. Until then, test status and capability flags must be accurate.

The stock SERVO42C is not an independently certified emergency stop. GRBL stopping step pulses alone is not equivalent to disabling the servo. A vertical axis may drop when torque is removed.

## Commissioning regression: ADC trigger
The first physical MOTOR report showed one ADC/DMA completion despite many minutes of SysTick uptime. The factory sequence enables TIM0 in ADC EXTTRIGGER1 (0x400024BC bit 0); this was omitted. The corrected shared acquisition setup enables it only after configuring DMA and disables it during flash maintenance. Before any calibration motion, check that ADC samples advance continuously, ADC feedback stays fresh, raw encoder follows manual rotation, and timing overruns remain bounded. Verify the new readiness mask and the copied report agree. Save settings with EN inactive, reboot, then assert EN for an unloaded sweep. Do not proceed if the acquisition check fails. Native tests verify register programming and readiness conditions, not physical switching.

### UART after continuous ADC acquisition
If UART stops responding when ADC acquisition is restored, compare the MOTOR and inhibited BRINGUP images at 115200 baud using identical wiring. MOTOR now reads the encoder at the 1 ms position tick while its output gate is closed, instead of doing redundant SPI reads at every DMA completion. Current sensing and electrical trips remain active; energized current-loop encoder reads are unchanged. Confirm serial reliability and ADC rate before any sweep. This is a reduction in idle ISR workload, not physical proof of the UART failure mechanism.

## UART/ADC scheduling revision
Factory `control_flow.c` disables DMA requests when drive output is inactive. Our revised acquisition keeps the timer running but pauses DMA after one completed sample with output off; the 1 ms tick rearms it. With output energized, DMA is continuous and the existing current/encoder protection remains in force. ARM and CAL_START resume full-rate DMA before releasing the command lock, with inactive initial compare values. Both images should report roughly 1 kHz idle acquisition; confirm on the board before calibration. The UART ISR now distinguishes TX ownership from a stale TC flag and discards corrupted RX frames. Studio permits one read-only timeout retry and gives TX-to-RX turnaround time; no write retry. These are source-level and simulated-register checks, not measured target timing.

The factory current controller uses the hardware divider at 0x40021800–0x40021814. The current-loop scale and load divisions now use the same unsigned divider on target with a bounded wait and software fallback; native tests exercise exact software arithmetic. Sweep raw encoder sampling is performed by the 1 ms position tick because its electrical angle is commanded rather than derived from the encoder. Normal energized commutation retains fast encoder reads. Confirm actual current-loop execution margin on the board before loaded operation.

### Guided setup transaction
Studio automatically verifies output off, asserts software EN inhibit, confirms effective EN inactive, and only then changes configuration or writes flash. No automatic arming. Explicit Arm/Start sweep releases software inhibit and checks effective permission for the selected L/H/Hold EN mode. Hold ignores external EN; independent power stop is required. Electrical recovery with missing calibration uses an independent healthy idle dwell and clears only the electrical bit, preserving encoder interlock. An active electrical fault still blocks movement and settings.

### First calibration without saved settings
The initial sweep no longer requires a settings record to have been loaded at boot (readiness bit 8 is retired). The validated RAM drive configuration, fresh feedback, external enable, inactive travel limits and all electrical/timing protections remain mandatory. Normal ARM is unchanged. Studio checks the drive configuration against the sweep snapshot, saves settings with effective EN inhibited, and only then begins the LUT transaction. The user reboots once after both records are verified. A rejected save leaves the sweep in RAM and does not erase the LUT.

### Energized transition audit
HC32 vendor DDL identifies DMA CONFB bit19 as FIS_IE (completion interrupt mask), not channel enable. Idle now gates TIM0 ADC triggering as well, leaving the DMA channel configured. STAT=0 is a stale/spurious NVIC request, not an electrical error; true noncompletion DMA errors still trip. A single queued completion is serviced immediately; three consecutive queued completions or a measured 1 ms overrun trips timing. Calibration first computes the full current-control path for 10 ms without opening PWM gates; consecutive full-rate feedback and position ticks are required before power is enabled. This is a guarded transition, not physical qualification of the driver. The original fault 56 cannot be proven to have originated in these defects without the post-fault report and measured energized timing.

## Calibration comparison (0.1.6)

Factory calibration explicitly pauses ordinary control, aligns phase zero for 1200 ms, advances two (geometry 25) or four (geometry 50) 128-count electrical substeps per knot with 50 ms dwell, takes 102 samples with min/max rejection, and averages forward/reverse knots across wrap. The custom sweep now uses the same sample count and trimmed circular mean, with one read per 1 ms tick, plus a final phase-zero settling interval. The initial 10 ms inactive-gate feedback check, electrical/timing trips, and host lease remain mandatory. Select EN Hold in Studio if no external enable is available; Hold never arms automatically. L/H still enforce external EN. Both raw encoder validity and calibrated LUT validity are checked separately. The managed LUT uses the same 16384 x 16-bit flash range and CRC-protected journal; the stock knot markers are not fabricated. Exact physical current mapping remains unvalidated; no increase in raw current, PWM limit, or protection limits is part of this change.
