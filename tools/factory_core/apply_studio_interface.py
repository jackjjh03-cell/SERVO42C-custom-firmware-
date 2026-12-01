#!/usr/bin/env python3
"""Apply the minimal Studio interface to the pinned factory-derived R02 source.

Do not alter the control loop, timers, ADC/DMA, calibration or flash layout.
The upstream exhaustive Thumb-model test is extended to exercise the two
new read-only selectors through the actual compiled UART dispatcher.
"""
import argparse
from pathlib import Path

IDENTITY = 0x4F533432  # OS42
ABI = 0x00010001      # interface revision 1; factory diagnostic selectors
SOURCE_OLD = "uint32_t sysinfo_read(uint32_t index){\n"
SOURCE_NEW = SOURCE_OLD + """    if(index==0xfeu)return 0x4f533432u;
    if(index==0xfdu)return 0x00010001u;
"""
TEST_OLD = "  assert value==want,(idx,payload.hex(),hex(want))"
TEST_NEW = """  if idx==0xfe:want=0x4f533432
  if idx==0xfd:want=0x00010001
""" + TEST_OLD

def apply(root):
    changes = (
        (root / "factory/src/sysinfo.c", SOURCE_OLD, SOURCE_NEW),
        (root / "tools/test_sysinfo.py", TEST_OLD, TEST_NEW),
    )
    # Validate both pinned-source anchors before touching any file.
    pending = []
    for path, old, new in changes:
        content = path.read_text(encoding="utf-8")
        if content.count(old) != 1 or new in content:
            raise ValueError("Unexpected or already modified factory source: " + str(path))
        pending.append((path, content.replace(old, new, 1)))
    for path, content in pending:
        path.write_text(content, encoding="utf-8")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    apply(parser.parse_args().source)
