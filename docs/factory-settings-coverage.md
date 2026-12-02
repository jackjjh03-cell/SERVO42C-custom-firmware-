# Factory settings coverage

Reference: pinned 8b8e51611a0a497b6cec638fbcdfb0de16a47391, factory src/commands.c, menu.c and sysinfo.c. No firmware changes in this audit. Every native persistent menu command is accounted for.

| Command | Factory action | Studio disposition |
|---|---|---|
| 80 | Calibrate closed loop | Guarded Calibration page |
| 81 | Motor type | Read-only geometry; use original OLED motor type and recalibrate |
| 82 | Control mode 0–2 | Guarded explicit OPEN/FOC/UART switch |
| 83 | Ma index 0–12 | Mode-profile editor, raw stored OPEN current |
| 84 | Microsteps | System, 1–256; derived scale verified |
| 85 | EN L/H/Hold | System |
| 86 | Direction CW/CCW | System |
| 87 | Display sleep | System |
| 88 | Protection | System; retains factory off readback, does not remotely disable protection |
| 89 | Interpolation | System |
| 8A/8B | Baud/address | Guarded endpoint handoff on UAR1 |
| 8C | ACC menu index | Read-only index; raw current-loop gain via A4, not trajectory acceleration |
| 90–94 | Origin configuration/capture/movement | Read-only configuration; original OLED/standalone path retained because saved origin may initiate motion |
| A1–A3 | PID raw gains | Mode-profile editor; temporary trial path separate |
| A4 | Current-loop gain | Mode-profile editor |
| A5 | PWM limit | Mode-profile editor |
| 3F | Factory restore | Onboard only; destructive reset not a generic Studio setting |

Fields 10, 11, 14–20 now appear on System as native readback, with restricted or derived status. Configuration remains accessible on the original controller; do not reinterpret native saved origin as host position zero.

Programmer qualification: manufacturer HC32L130 page https://www.xhsc.com.cn/product/1245.html lists XHSC ISP V2.23. No verified supported UART CLI found. The integrated update workflow launches the installed GUI without command arguments, validates the exact local package and two independent pre-flash reads, then verifies all 64 KiB of a separate readback. SWD alternatives require supported probes and hardware qualification.
