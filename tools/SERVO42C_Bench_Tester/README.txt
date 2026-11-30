SERVO42C Bench Tester 2.0
Arduino Uno + CNC Shield V3 / Windows-compatible PC application

QUICK START
1. Extract all files. Open SERVO42C_Bench_Tester.ino in Arduino IDE (Uno, 16 MHz ATmega328P), select COM port, upload. This replaces GRBL.
2. Install Python 3.8 with Tcl/Tk on Windows 7, or a compatible newer Python on newer systems. Run Setup Bench Tester.cmd once; then Start Bench Tester.cmd. Alternatively: python -m pip install pyserial==3.5; python bench_app.py.
3. Enter optional Hardware details (board, supply, motor, scope and wiring). Disconnect the servo. Select Arduino COM port in the app (not the servo UART port), Connect. Arduino may reset when opening COM. Do not open Serial Monitor at the same time.
4. Select a guided test. Read the description and click Run selected test. Record Pass/Unexpected/Not tested and measured values or observations. The first tests verify signals with the servo disconnected.
5. After verifying wiring and physical enable polarity, connect the servo via a suitable interface, choose its firmware type, and confirm the safety checkbox. Stock/Qualified MOTOR only can request enable. BRINGUP permits signal tests but not motor movement.
6. Attach selected scope photos, Studio reports or CSV files with Attach files. Export test ZIP saves the session CSV, summary.json, test descriptions and chosen attachments. Review the ZIP for private information before sharing or posting a GitHub issue. Nothing uploads automatically.

SIGNALS / SAFETY
D2 X STEP; D5 X DIR; D8 shared EN; D13 pulse-train marker. Standard GRBL-compatible shield pin assignments; verify your shield. Remove plug-in stepper drivers. Do not use shield motor power or motor terminals. USB powers Uno; servo uses its appropriate independent supply.
D8 active LOW at Uno by default (EN_ACTIVE_LOW in sketch), not necessarily at target after an interface. SERVO42C input COM wiring and optocoupler requirements are board dependent: verify against the specific revision and use an appropriate buffer/interface. Never assume COM is ground or connect motor supply to Uno. Confirm inactive state with a meter/scope BEFORE connecting. Arduino pins can be high impedance during reset; hardware inhibit must remain safe during boot/disconnection. Use independent physical power removal. Serial STOP is not an emergency stop.
Scope conventional ground clip only on verified compatible ground. Never attach it to a motor terminal, bridge switching node or high-side gate. Verify physical measurement points and equipment ratings. Stock or hardware-qualified motor only, secured unloaded motor; no machine axis. Start at small pulse counts and low speeds. No acceleration ramp.

CONTROLS
Select Arduino only, Stock, BRINGUP or Qualified MOTOR. The app does not identify servo firmware itself. Select configured motor full steps/rev and microsteps. Nominal travel and RPM are calculated, not measured. Each energized action needs explicit confirmation. HOLD expires in 10 s; MOVE finishes disabled and is limited to 9 s. Signal test <=10 s. Timer1 generates nominal 50% duty STEP at 20–5000 Hz. D13 marks train, not servo internal timing. Heartbeat required every 1.2 s while enable requested. Independent stop still required.

SERIAL PROTOCOL (115200, newline)
HELLO / STATUS / HELP / PING / STOP
PULSE 100 100 +     100 pulses at 100 Hz, EN inactive
MOVE 200 200 +      explicit enable and bounded movement
HOLD                request up to 10 s enable
Manual enabled tests require periodic PING; prefer the app. STOP may truncate a pulse. Reported pulse counts count completed generated pulses, not target acceptance or actual motion.

LIMITATIONS
Logs only Uno-generated signals, user observations and selected files. No automatic scope capture, servo position measurement, current measurement or direct Studio integration. A new test is not automatically a pass. Python and simulated interface tests are not physical verification. AVR compiler and Windows 7 hardware unavailable in creation environment. Compile/upload the sketch and verify disconnected timing and physical inhibit before connecting.
