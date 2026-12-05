# UART audit

The UART setup routine in the pinned factory source does not depend on the motor-control mode. Stock firmware starts UART after normal startup and disables it in magnet lock. The current candidate starts read-only diagnostics before its ADC and magnet checks and rejects motor and settings commands until startup completes. See the [startup recovery notes](../firmware/README.md#startup-recovery).

The new transport checks retain the original hardware initialization and serial format. Valid saved baud rates (9600, 19200, 25000, 38400, 57600 and 115200) and E0-E9 addresses are retained. Invalid stored values fall back to 115200 and E0. Baud changes made locally during startup remain deferred until normal startup; a normal running controller may reconfigure baud even if its runtime feedback state is nonzero.

The packet parser now requires a real received address at the start, selects the native packet length from its opcode, accepts address-valued payload/checksum bytes and validates the checksum before dispatch. No motion is triggered by a read-only command. Studio uses the existing native 0x8D diagnostics and guarded 0x8E mode selection; external STEP/DIR continues in OPEN and FOC.

The compiled regression exercises all diagnostic selector bytes at all ten addresses, checksum and noise recovery, and modeled native RX/TX interrupt operation across all three modes and six supported baud rates. This is not a physical electrical UART or motor test.

Native remote baud/address commands change the endpoint without a guaranteed acknowledgement at the old settings. On UAR1-capable firmware Studio supports a guarded one-at-a-time change, with output inhibited and read-only probing at both endpoints. Older firmware requires the OLED menu. Studio sends each setter once. The firmware expires a partial frame after an idle gap and drops bytes that fail hardware framing or parity checks.

In a two-controller test of the compiled UART interrupt code, the peer ignored the host's request to the other address. The peer then issued its own diagnostic reply when fed the first controller's valid encoder response. Native replies and requests use the same address range and checksum. A shared-adapter implementation needs a topology that keeps controller replies out of peer RX pins and must satisfy the [shared-adapter bench checks](../../docs/factory-candidate-validation.md#shared-uart-adapter).

A Linux virtual-port test measured 3.003 seconds of queueing for the second address when a single lock serialized both sessions and a native mode change timed out at the first address. That matches Studio's three-second response window for slow commands. A shared-port scheduler needs an admission rule for slow transactions while another address needs time-critical Stop, Disable or lease renewal. The test measured the host queue and used a read-only request at the second address.

Studio's shared-adapter mode serializes individual native request/reply pairs. It gives Stop and Disable priority, followed by active lease renewal, and reserves slow operations for an exclusive session. Missing or invalid replies leave a recovery gap before the next frame. The shared mode uses the existing addressed firmware. The compiled checks cover the controller's idle and receive-to-reply pin states. Physical behavior with a powered-off controller on the return path remains a bench check.

Diagnostic selector `0xCE` returns the BUS1 signature on firmware with complete foreign-frame consumption and idle-gap receive recovery. Studio requires it on each shared connection. A comparison against the byte-matched older published application reproduced an unsolicited diagnostic response to a foreign request containing address-like payload data. The BUS1 parser consumes the entire foreign frame. Dedicated adapters retain the existing protocol and support for older firmware.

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
