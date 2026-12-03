# Development approach

The current firmware is based on the original SERVO42C factory implementation. Development takes place on `main`.

Keep the factory motor-control and encoder calibration routines intact. Add communications, configuration and control features at the existing integration boundaries. Every change must pass the compiled regression tests, original control comparison, flash bounds and Studio tests before publishing the matching firmware and application.

Prioritize reliable UART communication and configuration across OPEN, FOC and UART, followed by motor enable/disable, finite moves, jogging, mode profile restoration and tuning. Use the [bench procedure](../../docs/factory-candidate-validation.md) when checking the controller itself.

See [current integration status](integration-status.md) and [UART audit](uart-audit.md) for implementation details.
