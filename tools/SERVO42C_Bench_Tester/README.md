# SERVO42C Bench Tester

A small Arduino Uno and CNC Shield test utility for generating STEP/DIR/EN signals and keeping track of bench tests. It has its own PC application and is separate from Studio.

## Setup

1. Upload [SERVO42C_Bench_Tester.ino](SERVO42C_Bench_Tester.ino) to an Arduino Uno. This replaces the sketch already on it.
2. Install Python with Tk support.
3. Run **Setup Bench Tester.cmd**, followed by **Start Bench Tester.cmd**.
4. Select the Arduino's COM port, not the servo controller's UART port.
5. Test the Arduino outputs with the servo disconnected before connecting the controller.

The sketch still needs AVR compilation and hardware testing. Check the [wiring instructions](README.txt) before using it. Energized tests are for stock or hardware-qualified controllers only.

## Using the tester

Select a guided test to generate pulses or check the enable signal. Record your observations and measurements as you go. Scope photos and Studio reports can be attached and exported in a ZIP with the test results.

The tester records the pulses it sends, not the actual motor position or current. Firmware categories in the dropdown are selected manually.

To run the Python tests from this directory:

```sh
python -m unittest test_bench
```

[Wiring and commands](README.txt) | [Scope testing](../../docs/bringup-scope.md) | [Project home](../../README.md)
