"""Read-only inspection of a complete HC32L130 64 KiB flash backup.

Never writes to a controller or prints its board-specific identity bytes.
A structural check is not evidence of correct commutation or working hardware.
"""
import argparse
import hashlib
import json
import struct
import zlib
from pathlib import Path

FLASH_SIZE = 0x10000
NATIVE_SETTINGS_START = 0x7C00
NATIVE_SETTINGS_END = 0x7E00
NATIVE_RECORD_BYTES = 64


def committed_settings(data):
    """Yield committed settings records from newest to oldest."""
    for address in range(NATIVE_SETTINGS_END-NATIVE_RECORD_BYTES,
                         NATIVE_SETTINGS_START-1, -NATIVE_RECORD_BYTES):
        record = data[address:address+NATIVE_RECORD_BYTES]
        if record[:2] != b"\xff\xff" and record[54:56] == b"\x01\x00":
            yield address, record

def parse_hex(raw, size=FLASH_SIZE, require_complete=True):
    data = bytearray(b"\xff" * size)
    seen = bytearray(size)
    base = 0
    ended = False
    for line in raw.decode("ascii").splitlines():
        line = line.strip()
        if not line:
            continue
        if ended or not line.startswith(":"):
            raise ValueError("Invalid Intel HEX record or data after EOF")
        try:
            rec = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise ValueError("Invalid HEX digits") from exc
        if len(rec) < 5 or len(rec) != rec[0] + 5 or sum(rec) & 255:
            raise ValueError("Intel HEX length or checksum mismatch")
        count, hi, lo, kind = rec[:4]
        address = (hi << 8) | lo
        payload = rec[4:-1]
        if kind == 0:
            start = base + address
            end = start + count
            if end > size or any(seen[start:end]):
                raise ValueError("Overlapping or out-of-range flash data")
            data[start:end] = payload
            seen[start:end] = bytes([1]) * count
        elif kind == 1 and address == 0 and count == 0:
            ended = True
        elif kind in (2, 4) and address == 0 and count == 2:
            base = int.from_bytes(payload, "big") << (4 if kind == 2 else 16)
        elif kind in (3, 5) and address == 0 and count == 4:
            continue
        else:
            raise ValueError("Unsupported or malformed Intel HEX record")
    if not ended or (require_complete and not all(seen)) or (not require_complete and not all(seen[:192])):
        raise ValueError("Incomplete 64 KiB backup; missing bytes are not assumed erased")
    return bytes(data)

def load(path):
    path = Path(path)
    raw = path.read_bytes()
    if path.suffix.lower() == ".hex":
        return parse_hex(raw)
    if len(raw) == FLASH_SIZE:
        return raw
    if raw.lstrip().startswith(b":"):
        return parse_hex(raw)
    raise ValueError("Expected complete 64 KiB binary or Intel HEX backup")

def inspect(data):
    if len(data) != FLASH_SIZE:
        raise ValueError("Expected 64 KiB")
    sp, reset = struct.unpack_from("<II", data)
    markers = struct.unpack_from("<HH", data, 0x7f94)
    lut = struct.unpack_from("<16384H", data, 0x8000)
    steps = [((b - a + 32768) & 65535) - 32768
             for a, b in zip(lut, lut[1:] + lut[:1])]
    winding = sum(steps)
    return {
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "vector_plausible": 0x20000000 < sp <= 0x20002000 and sp % 4 == 0
                            and reset & 1 == 1 and (reset & ~1) < 0x7a00,
        "custom_settings_region_non_erased_bytes": sum(x != 255 for x in data[0x7600:0x7a00]),
        "factory_calibration_markers": list(markers),
        "lut_crc32": "{:08x}".format(zlib.crc32(data[0x8000:]) & 0xffffffff),
        "lut_winding_counts": winding,
        "lut_forward_steps": sum(x > 0 for x in steps),
        "lut_reverse_steps": sum(x < 0 for x in steps),
        "lut_flat_steps": sum(x == 0 for x in steps),
        "lut_max_abs_step": max(map(abs, steps)),
        "lut_structure_plausible": markers == (1, 1) and abs(winding) == 65536
                                    and -32768 not in steps,
        "note": "Structure only; does not validate physical alignment, current sensing, or hardware."
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup")
    parser.add_argument("--compare", help="Independent second complete read of the same controller")
    args = parser.parse_args()
    try:
        data = load(args.backup)
        report = inspect(data)
        if args.compare:
            report["second_read_identical"] = data == load(args.compare)
        print(json.dumps(report, indent=2))
        return 1 if report.get("second_read_identical") is False else 0
    except (OSError, ValueError) as exc:
        parser.exit(2, "Backup inspection failed: {}\n".format(exc))

if __name__ == "__main__":
    raise SystemExit(main())
