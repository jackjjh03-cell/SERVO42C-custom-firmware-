# Development

This directory is for contributors. Normal users only need the firmware, Studio and user guides linked from the [project home](../README.md).

| Directory | Contents |
| --- | --- |
| [firmware](firmware/) | Source integration, compiler configuration, firmware regression and publication tools |
| [tests](tests/) | Studio unit and GUI integration tests |
| [notes](notes/) | Internal verification notes, implementation history, audits and checklists |

Studio’s serial protocol, motion and tuning libraries and backup inspection utility are in `studio/core/`. Firmware generation and regression tools are in `development/firmware/`.

- [Firmware build instructions](firmware/README.md)
- [Integration status](notes/integration-status.md)
- [UART protocol audit](notes/uart-audit.md)
- [Development checklist](notes/development-checklist.md)

Run tests from the repository root: `python -m unittest discover -s development/tests -p 'test_studio*.py'`. The complete build and verification sequence is defined in the [Actions workflow](../.github/workflows/factory-core.yml).

The README dashboard image is an actual Tk screenshot with simulated data. To regenerate it on Linux, install Tk, Pillow and Xvfb, then run `xvfb-run -a -s '-screen 0 1440x1280x24' python3 development/capture_dashboard.py docs/assets/studio-dashboard.png`.
