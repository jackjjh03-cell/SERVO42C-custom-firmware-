SERVO42C BENCH TESTER
Arduino Uno + CNC Shield V3

SETUP
1. Open SERVO42C_Bench_Tester.ino in Arduino IDE and upload it to an
   Arduino Uno (16 MHz ATmega328P). This replaces the existing sketch.
2. Install Python with Tk support. Python 3.8 is intended for Windows 7.
   Run Setup Bench Tester.cmd, then Start Bench Tester.cmd.
   Alternatively:
     python -m pip install pyserial==3.5
     python bench_app.py
3. Disconnect the servo and select the Arduino's COM port in the app.
   Close Serial Monitor first. Opening the port may reset the Uno.
4. Run the guided signal tests and check the outputs before connecting
   the servo.

WIRING
D2   X STEP
D5   X DIR
D8   Shared EN
D13  Pulse-train marker

Check your shield's pin assignments and remove the plug-in drivers.
Do not use the shield's motor power or motor terminals. Power the Uno
from USB and the servo from its own suitable supply.

EN is active LOW on D8 by default (EN_ACTIVE_LOW in the sketch).
Verify actual polarity and the controller's input voltage/current
requirements after any interface circuit. Do not assume COM is ground.
Never connect motor supply voltage to the Uno. Arduino pins may be high
impedance during reset, so check the hardware inhibit before connecting.

TESTING
Start with low speed and small pulse counts on a secured unloaded motor.
Only stock or hardware-qualified controllers should be energized. Use
an independent motor power cutoff; serial STOP is not an emergency stop.

Verify scope ground and probe ratings. Do not attach a grounded probe
clip to a motor terminal, bridge switching node or high-side gate.

Choose a guided test, record measurements and mark the result. Attach
scope photos, Studio reports and CSV files if needed. Export test ZIP
saves the session CSV, summary.json, test descriptions and attachments.
Nothing is uploaded automatically.

CONTROLS
The dropdown has Arduino only, Stock, BRINGUP and Qualified MOTOR
categories. These are manual test selections; the app does not detect
the controller firmware. Only Stock and Qualified MOTOR allow an enable
request. Do not select a qualified category to bypass restrictions.

Enter full steps/rev and microsteps. Displayed travel and RPM are
calculated, not measured. HOLD expires after 10 seconds. MOVE lasts
up to 9 seconds and finishes disabled. Signal tests last up to 10 seconds.
Timer1 generates STEP at 20-5000 Hz with nominal 50% duty. There is no
acceleration ramp. Enabled tests require a heartbeat every 1.2 seconds.

SERIAL COMMANDS (115200, newline)
HELLO / STATUS / HELP / PING / STOP
PULSE 100 100 +    100 pulses at 100 Hz, EN inactive
MOVE 200 200 +     Enabled bounded movement
HOLD              Request up to 10 seconds of enable

Use PING during enabled manual tests. STOP may truncate a pulse.
The pulse counter reports completed generated pulses, not motor movement.

NOTES
The helper does not measure motor position or current, capture scope
waveforms automatically or connect directly to Studio. The sketch still
needs AVR compilation and physical testing. Verify signal timing and
the inactive enable state with the controller disconnected first.
