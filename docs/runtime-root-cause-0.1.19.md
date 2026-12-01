# Runtime audit: 0.1.19 (development, not hardware-qualified)

No new physical test has been performed. Do not treat this build as a verified motor repair.

0.1.13: CAL_START accepted, UART failed, 21,088 drops recorded. Current/position/command maxima 1713/2544/4710 cycles at 48 MHz; current deadline 2400 cycles. Electrical incident: scale 1321, DMA and direct ADC slots 1/2 both 4095, compares before close 1192/1200/1200/1200, knot zero. Dual saturation exists in ADC registers, not just DMA data. Physical cause remains unproven.

0.1.14: raw encoder valid, idle ADC healthy, no powered sweep, fault 8 (missing LUT). Flash OP=2 admission failed (stage 3, CR=0x204, SLOCK=0, IFR=0). CR WAIT and standby bits are not themselves an erase error. See fault24-followup-0.1.15.md. Later changes are not hardware validated.

Changes: move load calculation from 20 kHz feedback to 1 kHz position tick while retaining per-sample rail and trip checks; checksum calibration packets outside motor state lock; retry keyed register writes including SLOCK; reject flash protection alarms even for blank target; compact drive serialization without changing protocol or storage layout. Test both motor geometries at 20 ADC samples per position tick; replay rejected OP, temporary unlock failure and protection alarm. Local suite passed all 42 groups. Optimized MOTOR link 29,984 bytes, static RAM 3,544, reserved stack 2,048.

Remaining: physical flash admission, actual ADC rail cause, target ISR timing under UART traffic, calibration/persistence/reboot, FOC/OPEN/UART motion. Host tests are not silicon validation. No raised current or suppressed faults. No recommendation to flash merely because CI passes.
