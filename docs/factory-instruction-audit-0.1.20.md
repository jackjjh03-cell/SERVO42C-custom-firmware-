# Factory instruction audit — development 0.1.20

Not a hardware-qualified release. Last supplied actual report identifies itself as 0.1.14. Do not infer results for newer versions.

## Flash

Decoded original same-board factory dump: sector erase at 0x1188, unlock at 0x1214, operation sequence at 0x11c6–0x11d2. Factory key stores occur at 0x11c6 and 0x11c8 and the protected CR write at 0x11d2, with no intervening writes. In actual GitHub Actions 0.1.14 MOTOR artifact (commit 8274548, run 46636345393), the separate key callback at 0x6de0 is called at 0x6e3e and a stack write at 0x6e4a precedes the later CR callback at 0x6e62. This is an exact machine-code discrepancy consistent with the reported protected-write refusal; the capture does not establish the silicon's unlock-latch behavior. The later SRAM routine already removed that difference. New linked-image verifier now decodes the literal loads and the three consecutive stores, including the target address/value ABI. It does not merely check symbol placement.

## Calibration scheduling

Factory current IRQ 4 is priority 0, with timer 2/position and UART at priority 1. Custom 0.1.19 puts ADC, enable and SysTick at priority 1, and UART at priority 0. The 0.1.13 report measured a position handler peak of 2544 cycles (53 us), longer than the 2400-cycle ADC interval. During calibration only, lower SysTick to priority 2 while keeping UART at 0 and current/enable at 1. SPI acquisition is now preemptible; atomically publish encoder result and serialize shared state updates, checking the current sweep state after acquisition. Restore ordinary serialized motor priority on exit. Preserve electrical trips; detect pending SysTick when active. This eliminates the specific same-priority SPI blocking mechanism, not all sources of latency. Normal motion scheduling is unchanged.

Stock also performs an energized startup feedback qualification absent in custom. Do not reproduce that excitation blindly on this hardware after the recorded dual rail incident. Prior rail snapshot was captured at a small commanded duty (compare 1192/1200), not evidence of excessive commanded current. No available software capture proves the physical cause of ADC saturation or successful flash write.

Local: 42/42 CTest groups passed, linked MOTOR 30144 of 30208 bytes; static RAM 3544, reserved stack 2048. New linked BYPASS verifier passed. No physical test performed; no recommendation to flash based on these checks alone.
