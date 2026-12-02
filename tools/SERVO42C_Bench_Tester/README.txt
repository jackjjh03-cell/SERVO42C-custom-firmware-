SERVO42C BENCH TESTER
Arduino Uno + CNC Shield V3 / standalone desktop application

PURPOSE
Generate repeatable external STEP/DIR/EN signals and record test observations.
This is an optional helper, separate from the controller UART and Studio.

QUICK START
1. Open SERVO42C_Bench_Tester.ino in Arduino IDE, choose Arduino Uno (16 MHz ATmega328P), select COM port, upload. This replaces the existing Uno sketch.
2. Install Python with Tcl/Tk. Python 3.8 is the intended Windows 7 baseline. Run Setup Bench Tester.cmd once, then Start Bench Tester.cmd.
   Terminal alternative: python -m pip install pyserial==3.5
   python bench_app.py
3. Disconnect the servo. Select the Arduino COM port (not the controller UART). Arduino may reset when opening COM; close Serial Monitor first.
4. Select a guided signal test. Verify disconnected outputs and record Pass/Unexpected/Not tested and measurements.
5. Before connecting the controller, verify wiring, logic levels, EN polarity and independent power removal. Energized tests are for stock or independently hardware-qualified controllers only.
6. Record board, supply, motor, scope and wiring details as appropriate. Attach selected scope photos, Studio reports or CSV files. Export test ZIP saves the session CSV, summary.json, test descriptions and chosen attachments. Review for private information; nothing uploads automatically.

SIGNALS AND SAFETY
D2: X STEP
D5: X DIR
D8: shared EN
D13: pulse-train marker

Verify your shield pin assignments. Remove plug-in stepper drivers. Do not use shield motor power or motor terminals. USB powers the Uno; the controller uses its own appropriate supply.

D8 is active LOW on the Uno by default (EN_ACTIVE_LOW in the sketch). Actual controller polarity after an interface may differ. Verify the board-specific COM wiring and input voltage/current requirements before connection. Never assume COM is ground or connect motor supply to Uno. Arduino pins can be high impedance during reset; the hardware inhibit must remain safe during boot and disconnection. Serial STOP is not an emergency stop.

Use a secured unloaded motor and independent physical power removal. Start with small pulse counts and low speeds; the helper does not generate acceleration ramps. Verify scope ground compatibility and ratings. Never attach a conventional grounded probe clip to a bridge switching node, motor terminal or high-side gate.

CONTROLS
The firmware dropdown retains the existing Arduino only, Stock, BRINGUP and Qualified MOTOR labels. These are manual test categories, not downloads. Only Stock and Qualified MOTOR can request motor enable; do not select a qualified category to bypass restrictions on an unqualified controller.

Select motor full steps/rev and microsteps. Travel and RPM are nominal calculations, not measurements. Each energized action requires explicit confirmation. HOLD expires in 10 s; MOVE is limited to 9 s and finishes disabled. Signal test <=10 s. Timer1 generates nominal 50% duty STEP at 20–5000 Hz. D13 marks the generated pulse train. Heartbeat required every 1.2 s while enable is requested.

SERIAL PROTOCOL (115200, newline)
HELLO / STATUS / HELP / PING / STOP
PULSE 100 100 +     100 pulses at 100 Hz, EN inactive
MOVE 200 200 +      explicit enable and bounded movement
HOLD                request up to 10 s enable

Manual enabled tests require periodic PING; prefer the app. STOP may truncate a pulse. Reported pulse counts describe completed generated pulses, not controller acceptance or measured movement.

LIMITATIONS
Logs generated signals, user observations and selected files. No automatic scope acquisition, servo position measurement, current measurement or direct Studio integration. The Python tests are not physical verification. Compile/upload the Arduino sketch and check disconnected timing and inhibit before connecting hardware. The current controller firmware remains experimental.
