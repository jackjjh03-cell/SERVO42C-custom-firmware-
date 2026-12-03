# UART audit

The UART setup routine in the pinned factory source does not depend on the motor-control mode. The factory's blocking startup/calibration sequence starts UART only after normal startup; its magnet-lock path deliberately disables UART and keeps the motor disabled. That path is not changed by this audit.

The new transport checks retain the original hardware initialization and serial format. Valid saved baud rates (9600, 19200, 25000, 38400, 57600 and 115200) and E0-E9 addresses are retained. Invalid stored values fall back to 115200 and E0. Baud changes made locally during startup remain deferred until normal startup; a normal running controller may reconfigure baud even if its runtime feedback state is nonzero.

The packet parser now requires a real received address at the start, selects the native packet length from its opcode, accepts address-valued payload/checksum bytes and validates the checksum before dispatch. No motion is triggered by a read-only command. Studio uses the existing native 0x8D diagnostics and guarded 0x8E mode selection; external STEP/DIR continues in OPEN and FOC.

The compiled regression exercises all diagnostic selector bytes at all ten addresses, checksum and noise recovery, and modeled native RX/TX interrupt operation across all three modes and six supported baud rates. This is not a physical electrical UART or motor test.

Known limits: UART is unavailable before normal startup completes or during the original magnet-lock state. Native remote baud/address commands change the endpoint without a guaranteed acknowledgement at the old settings. On UAR1-capable firmware Studio supports a guarded one-at-a-time change, with output inhibited and read-only probing at the old/new endpoints. Older firmware requires the OLED menu. No setter is retried. A truncated byte stream is not unambiguously distinguishable from valid payload without an inter-byte timeout; bounded read-only retries remain appropriate.

Local UartBaud Disable is a volatile transport latch, not an output-inhibit or flash setting. A stationary motor remains energized if already holding. Active UART movement blocks local transport disable, and reselecting the saved baud rate restores communication without a settings write. The compiled transport regression checks the latch, unchanged motor state and preserved settings. Physical UART timing and holding torque remain bench-test items.

## Grouped monitor interface (MON1)

Read-only 0x8D selector 0xCF returns the capability signature 0x4D4F4E31. Selectors D0–D4 return four eight-bit fields, and D5–D7 return two sixteen-bit fields, packed low-to-high in the order shown below. A value that does not fit returns 0xFFFFFFFF, prompting an individual read. All existing scalar selectors and checksum/address behavior remain intact. No frame size is changed.

| Selector | Fields, least significant first |
| --- | --- |
| D0 | Mode, direction, EN mode, protection |
| D1 | Drive, motion, stall, UART enable request |
| D2 | Encoder status, LUT ready, knot valid, LUT valid |
| D3 | PC inhibit, owner, storage fault, calibration fault |
| D4 | Startup state, calibration state, gate bits, display sleep |
| D5 | Microsteps, motor geometry |
| D6 | Stored OPEN Ma, PWM limit |
| D7 | ADC feedback 1, ADC feedback 2 |

Studio groups ordinary monitor acquisition only after capability discovery. Safety-critical values are not cached across acquisitions. Mode, direction, drive and calibration state are checked again, with a fresh gate check, before a grouped snapshot is accepted. Explicit setting and motion commands retain their original independent native admission checks. Grouped reads use existing RAM/peripheral status; they do not introduce new sensor acquisitions or change control-loop timing. Physical timing still requires bench qualification.
