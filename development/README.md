# Development

This directory is for contributors. Normal users only need the firmware, Studio and user guides linked from the [project home](../README.md).

| Directory | Contents |
| --- | --- |
| [firmware](firmware/) | Source integration, compiler configuration, firmware regression and publication tools |
| [tests](tests/) | Studio unit and GUI integration tests |
| [notes](notes/) | Internal verification notes, implementation history, audits and checklists |

The three runtime modules in `tools/factory_core/` and the backup inspection utility in `tools/` remain in their original locations so Studio can import them directly.

- [Firmware build instructions](../tools/factory_core/README.md)
- [Integration status](notes/integration-status.md)
- [UART protocol audit](notes/uart-audit.md)
- [Development checklist](notes/development-checklist.md)

Run tests from the repository root: `python -m unittest discover -s development/tests -p 'test_studio*.py'`. The complete build and verification sequence is defined in the [Actions workflow](../.github/workflows/factory-core.yml).
