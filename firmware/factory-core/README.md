# Factory-core R02 candidate

See [factory-core commissioning and recovery instructions](../../tools/factory_core/README.md). This image uses the original factory application boundary (0x7A00), not the custom MOTOR boundary (0x7600). A verified same-board stock backup must be restored before changing from MOTOR to this layout. The separate CI workflow publishes the application-only HEX and its exact build manifest here after validation. **Not physically qualified.**
