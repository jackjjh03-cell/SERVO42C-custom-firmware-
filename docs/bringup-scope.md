# Scope and bench observations

Use a secured unloaded motor, verified board revision, suitable current-limited supply, and independent power removal. Confirm stock operation and preserve two full same-board backups. Follow the [ordered qualification procedure](factory-candidate-validation.md) and [hardware reference](hardware.md).

Use the [Bench Tester](../tools/SERVO42C_Bench_Tester/) to check external STEP/DIR/EN signals with the controller disconnected first. Confirm actual interface voltage, EN polarity and safe state before connection. Arduino commands and serial Disable are not emergency stops.

Verify the measurement point, ground and equipment rating before connecting a probe. Do not attach a conventional earth-referenced ground clip to a motor terminal, floating switching node or high-side gate. Use appropriately rated differential or isolated instrumentation for floating bridge measurements. Only proceed with energized observations after verifying the hardware and native protection.

For each capture record board revision, firmware commit, supply, motor, identified signal, reference, coupling, probe attenuation, time/div and volts/div. Export the native Studio diagnostic report and available telemetry from the same session. Host-rate readings are not synchronized PWM-rate measurements or calibrated amperes. Stop at unexpected movement, noise, heating or current.

The obsolete BRINGUP capture instructions and previous failure investigations remain in the [pre-consolidation archive](https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/tree/229472629d0000b08b6689df932932479263b9b4/docs).
