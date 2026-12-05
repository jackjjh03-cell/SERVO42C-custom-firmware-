"""Prepare or verify a settings-only recovery image from complete flash reads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile

from .inspect_factory_backup import (
    FLASH_SIZE, NATIVE_SETTINGS_START as SETTINGS_START, NATIVE_SETTINGS_END as SETTINGS_END,
    committed_settings, inspect, load, parse_hex,
)

APPLICATION_END = 0x7A00
IDENTITY_VALUE = 0x7BFC
ENROLLMENT_MARKER = 0x7FFC
LUT_START = 0x8000
SAVED_MOTION = 22


def usable_settings(data):
    """Select the latest record using the recovery firmware's boot ranges."""
    for _, record in committed_settings(data):
        microsteps, alternate = struct.unpack_from("<HH", record)
        torque, current, half_current, geometry = struct.unpack_from("<4H", record, 26)
        if (1 <= microsteps <= 256 and alternate <= 256 and record[8] <= 2
                and record[9] <= 2 and all(record[i] <= 1 for i in (4, 10, 11, 12))
                and geometry in (25, 50) and current <= 2400 and half_current <= 1200 and torque <= 1200):
            return record
    return None


def recovery_page(backup, current, application):
    if len(backup) != FLASH_SIZE or len(current) != FLASH_SIZE:
        raise ValueError("Both controller reads must be complete 64 KiB captures")
    if len(application) != APPLICATION_END or current[:APPLICATION_END] != application:
        raise ValueError("The controller application differs from the supplied OpenSERVO42C HEX")
    backup_info = inspect(backup)
    if not backup_info["vector_plausible"]:
        raise ValueError("The backup has invalid application vectors")
    if (backup[APPLICATION_END:SETTINGS_START] != current[APPLICATION_END:SETTINGS_START]
            or backup[SETTINGS_END:] != current[SETTINGS_END:]):
        raise ValueError("The backup and current controller read differ in identity or calibration")
    if usable_settings(current) is not None:
        raise ValueError("The current settings journal still has a usable record")
    record = usable_settings(backup)
    if record is None:
        raise ValueError("The backup has no usable committed motor settings")
    if not backup_info["lut_structure_plausible"]:
        # OPEN does not use encoder calibration. Erased calibration cannot
        # help match the two reads, so require a populated identity value.
        identity = backup[IDENTITY_VALUE:SETTINGS_START]
        if (record[9] != 0 or identity in (b"\xff"*4, b"\0"*4)
                or backup[SETTINGS_END:ENROLLMENT_MARKER] != b"\xff"*(ENROLLMENT_MARKER-SETTINGS_END)
                or backup[LUT_START:] != b"\xff"*(FLASH_SIZE-LUT_START)):
            raise ValueError("Recovery requires intact calibration or confirmed OPEN settings with erased calibration and a populated board identity")
    # Preserve raw settings and record padding, while clearing legacy motion
    # state that was once allowed to persist across power cycles.
    record = record[:SAVED_MOTION] + b"\xff\xff" + record[SAVED_MOTION+2:]
    return record.ljust(SETTINGS_END-SETTINGS_START, b"\xff")


def checked_application(hex_path, manifest_path):
    hex_bytes = hex_path.read_bytes()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (not isinstance(manifest, dict)
            or manifest.get("source_repository") != "jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation"
            or manifest.get("application_limit") != APPLICATION_END
            or manifest.get("reserved_start") != APPLICATION_END
            or manifest.get("hex_sha256") != hashlib.sha256(hex_bytes).hexdigest()):
        raise ValueError("Application HEX does not match the OpenSERVO42C build manifest")
    image = parse_hex(hex_bytes, size=APPLICATION_END)
    if manifest.get("application_sha256") != hashlib.sha256(image).hexdigest():
        raise ValueError("Application bytes do not match the build manifest")
    return image


def page_hex(page):
    if len(page) != SETTINGS_END-SETTINGS_START:
        raise ValueError("Expected one settings page")
    lines = []
    for offset in range(0, len(page), 16):
        row = struct.pack(">BHB", 16, SETTINGS_START+offset, 0) + page[offset:offset+16]
        lines.append(b":" + (row + bytes((-sum(row)&255,))).hex().upper().encode("ascii"))
    return b"\n".join(lines) + b"\n:00000001FF\n"


def verify_recovery(original, programmed, page):
    if (len(original) != FLASH_SIZE or len(programmed) != FLASH_SIZE
            or len(page) != SETTINGS_END-SETTINGS_START):
        raise ValueError("Expected complete flash reads and one settings page")
    if (programmed[:SETTINGS_START] != original[:SETTINGS_START]
            or programmed[SETTINGS_END:] != original[SETTINGS_END:]):
        raise ValueError("Readback differs outside the settings page")
    if programmed[SETTINGS_START:SETTINGS_END] != page:
        raise ValueError("Readback of the settings page differs from the recovery image")


def write_new(path, data):
    """Write a complete image and publish it without replacing another file."""
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as temp:
            temp_name = temp.name
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
        if os.name == "nt":
            os.rename(temp_name, path)
        else:
            os.link(temp_name, path)
    finally:
        if temp_name is not None and os.path.exists(temp_name):
            os.unlink(temp_name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path, help="Known-good complete read from the same controller and motor")
    parser.add_argument("current", type=Path, help="Complete read after loss of the settings journal")
    parser.add_argument("--application", required=True, type=Path, help="Verified application HEX matching the current controller")
    parser.add_argument("--manifest", type=Path, help="Build manifest (defaults to BUILD.json next to the application)")
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--output", type=Path, help="New settings-only HEX file")
    operation.add_argument("--verify-after", type=Path, help="Complete read after programming the settings page")
    args = parser.parse_args()
    try:
        application = checked_application(args.application, args.manifest or args.application.with_name("BUILD.json"))
        current = load(args.current)
        page = recovery_page(load(args.backup), current, application)
        if args.output:
            write_new(args.output, page_hex(page))
            print("Produced settings-only HEX for 0x7C00–0x7DFF.")
        else:
            verify_recovery(current, load(args.verify_after), page)
            print("Settings page matches. All other flash bytes match the pre-recovery read.")
    except (OSError, ValueError) as exc:
        parser.exit(2, "Settings recovery failed: {}\n".format(exc))


if __name__ == "__main__":
    main()
