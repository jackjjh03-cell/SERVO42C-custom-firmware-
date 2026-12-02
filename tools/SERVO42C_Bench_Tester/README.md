# SERVO42C Bench Tester

An optional Arduino Uno and CNC Shield signal generator with a standalone desktop application. It provides repeatable STEP/DIR/EN test signals, guided bench tests, observations and report export. It is not required to use OpenSERVO42C Studio.

> Experimental utility. The Arduino sketch has not been AVR-compiled or hardware-tested. Verify its outputs with the servo disconnected before use. Energized tests are intended only for stock or independently qualified controllers.

## Quick start

1. Open [SERVO42C_Bench_Tester.ino](SERVO42C_Bench_Tester.ino) in Arduino IDE and upload it to an Arduino Uno. This replaces its existing sketch.
2. Install Python with Tcl/Tk and run **Setup Bench Tester.cmd**, then **Start Bench Tester.cmd**.
3. Select the Arduino's COM port, not the servo controller's UART port.
4. With the servo disconnected, verify STEP/DIR timing, actual enable polarity, signal levels and safe startup state.
5. Select a guided test and record measured results. Attach Studio reports or scope photographs and export a session ZIP.

See the [complete operating and wiring instructions](README.txt) before connecting the controller. Use separate suitable controller power and independent hardware power removal.

The application logs generated pulse counts and enable requests, not measured motor movement or current. The firmware selection is entered manually. Older labels still present in the helper are compatibility categories for historical tests, not current firmware downloads.

## Files

| File | Purpose |
|---|---|
| `SERVO42C_Bench_Tester.ino` | Timed test signal generation |
| `bench_app.py` | Desktop interface and report export |
| `bench_guides.py` | Guided test descriptions |
| `bench_protocol.py` | Serial request validation |
| `test_bench.py` | Protocol and preset tests |

Run `python -m unittest test_bench` from this directory to execute the Python tests.

[Scope and bench guide](../../docs/bringup-scope.md) | [Project overview](../../README.md)
