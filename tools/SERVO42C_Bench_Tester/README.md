# SERVO42C Bench Tester 2.0

Standalone Arduino Uno and CNC Shield test-signal generator with a Windows-compatible PC application. Use it to verify external STEP/DIR/EN signal timing and compare stock with a qualified controller. Legacy firmware labels remain in the helper for historical test sessions.

> **Experimental utility.** The Arduino sketch has not been AVR-compiled or hardware-tested. Verify the disconnected outputs and the actual controller interface before use. Never use energized tests on an unqualified motor controller.

## Quick start

1. Open [SERVO42C_Bench_Tester.ino](SERVO42C_Bench_Tester.ino) in Arduino IDE, select Arduino Uno and upload. This replaces GRBL on the Uno.
2. Install Python with Tcl/Tk (Python 3.8 is the intended Windows 7 baseline), run **Setup Bench Tester.cmd**, then **Start Bench Tester.cmd**.
3. With the servo disconnected, connect the Arduino COM port and select a guided signal test.
4. Verify wiring, physical EN polarity and independent power removal before connecting the servo.
5. Record observations, attach selected scope photos and Studio reports, then export a session ZIP.

See the [complete operating and wiring instructions](README.txt) before connecting hardware. The tool logs generated pulses and enable requests, not actual motor movement or current. The servo firmware selection is entered by the user.

## Files

- Arduino sketch: pulse generation and timed enable.
- `bench_app.py`: PC application.
- `bench_guides.py`: test instructions and expected observations.
- `bench_protocol.py`: serial command validation.
- `test_bench.py`: protocol and preset tests.
- Windows setup and start scripts.

From this directory, run `python -m unittest test_bench` to execute the Python tests. Review exported files for private information before attaching them to a [GitHub issue](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues).

[Scope testing guide](../../docs/bringup-scope.md) | [Project overview](../../README.md)
