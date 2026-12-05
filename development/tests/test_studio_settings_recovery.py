import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from studio.core.recover_settings import (
    APPLICATION_END, SETTINGS_START, SETTINGS_END, checked_application, page_hex,
    recovery_page, verify_recovery, write_new,
)


def settings_record():
    record = bytearray(64)
    struct.pack_into("<H", record, 0, 16)
    record[8:13] = bytes((2, 2, 0, 1, 1))  # UART, EN Hold, protection on
    struct.pack_into("<I", record, 16, 57600)
    struct.pack_into("<H", record, 20, 0xe3)
    struct.pack_into("<5H", record, 24, 0, 1080, 1200, 600, 25)
    struct.pack_into("<H", record, 54, 1)
    record[56:] = b"\xff"*8
    return record


def flash_pair():
    backup = bytearray(b"\xff"*65536)
    struct.pack_into("<II", backup, 0, 0x200015f8, 0xc1)
    backup[0x7bfc:0x7c00] = b"ID42"
    struct.pack_into("<HH", backup, 0x7f94, 1, 1)
    struct.pack_into("<16384H", backup, 0x8000, *(4*i for i in range(16384)))
    return backup, bytearray(backup)


class SettingsRecoveryTests(unittest.TestCase):
    def test_latest_usable_record_and_only_saved_motion_changes(self):
        backup, current = flash_pair()
        old = settings_record()
        recent = settings_record()
        struct.pack_into("<H", recent, 0, 64)
        struct.pack_into("<H", recent, 22, 0x8010)
        broken = bytearray(recent)
        broken[8] = 255
        backup[0x7dc0:0x7e00] = broken
        backup[0x7d80:0x7dc0] = recent
        backup[0x7c00:0x7c40] = old
        page = recovery_page(backup, current, current[:APPLICATION_END])
        self.assertEqual(page[:22], recent[:22])
        self.assertEqual(page[22:24], b"\xff\xff")
        self.assertEqual(page[24:64], recent[24:])
        self.assertEqual(page[64:], b"\xff"*448)
        self.assertEqual(backup[0x7d80:0x7dc0], recent)
        self.assertEqual(current[SETTINGS_START:SETTINGS_END], b"\xff"*512)
        self.check_hex_range(page)

    def check_hex_range(self, page):
        rows = page_hex(page).splitlines()
        self.assertEqual(rows[-1], b":00000001FF")
        self.assertEqual(len(rows), 33)
        recovered = bytearray()
        for index, row in enumerate(rows[:-1]):
            packet = bytes.fromhex(row[1:].decode("ascii"))
            count, address, kind = struct.unpack_from(">BHB", packet)
            self.assertEqual((count, address, kind), (16, SETTINGS_START+16*index, 0))
            self.assertEqual(sum(packet)&255, 0)
            recovered.extend(packet[4:-1])
        self.assertEqual(recovered, page)

    def test_refuses_healthy_mismatched_or_incomplete_controller(self):
        backup, current = flash_pair()
        backup[0x7c00:0x7c40] = settings_record()
        app = current[:APPLICATION_END]
        for offset in (0x7bfc, 0x7e00, 0x8000):
            mismatch = bytearray(current)
            mismatch[offset] ^= 1
            with self.assertRaisesRegex(ValueError, "identity or calibration"):
                recovery_page(backup, mismatch, app)
        healthy = bytearray(current)
        healthy[0x7c80:0x7cc0] = settings_record()
        with self.assertRaisesRegex(ValueError, "still has a usable record"):
            recovery_page(backup, healthy, app)
        with self.assertRaisesRegex(ValueError, "complete 64 KiB"):
            recovery_page(backup, current[:-1], app)
        with self.assertRaisesRegex(ValueError, "application differs"):
            recovery_page(backup, current, bytes(len(app)))

    def test_unsafe_source_ranges_and_incomplete_marker(self):
        backup, current = flash_pair()
        for index, width, value in ((0, 2, 0), (2, 2, 257), (4, 1, 2), (8, 1, 3), (9, 1, 3),
                                    (10, 1, 2), (11, 1, 2), (12, 1, 2), (26, 2, 1201),
                                    (28, 2, 2401), (30, 2, 1201), (32, 2, 0), (54, 2, 65535)):
            with self.subTest(offset=index, value=value):
                record = settings_record()
                record[index:index+width] = value.to_bytes(width, "little")
                backup[0x7c00:0x7c40] = record
                with self.assertRaisesRegex(ValueError, "no usable committed"):
                    recovery_page(backup, current, current[:APPLICATION_END])

    def test_after_programming_detects_missing_and_unrelated_changes(self):
        backup, current = flash_pair()
        backup[0x7c00:0x7c40] = settings_record()
        page = recovery_page(backup, current, current[:APPLICATION_END])
        programmed = bytearray(current)
        programmed[SETTINGS_START:SETTINGS_END] = page
        verify_recovery(current, programmed, page)
        with self.assertRaisesRegex(ValueError, "settings page differs"):
            verify_recovery(current, current, page)
        programmed[0x7e00] ^= 1
        with self.assertRaisesRegex(ValueError, "outside the settings page"):
            verify_recovery(current, programmed, page)

    def test_erased_calibration_allows_only_identified_open_backup(self):
        backup, current = flash_pair()
        for flash in (backup, current):
            flash[SETTINGS_END:] = b"\xff"*(len(flash)-SETTINGS_END)
            flash[0x7ffc:0x8000] = b"\x01\x00\xff\xff"  # Same enrollment bytes in both reads.
        record = settings_record()
        record[9] = 0  # OPEN can run without a calibrated encoder.
        record[22:24] = b"\xff\xff"
        backup[SETTINGS_START:SETTINGS_START+64] = record
        page = recovery_page(backup, current, current[:APPLICATION_END])
        self.assertEqual(page[:64], record)
        self.check_hex_range(page)
        for offset, value in ((SETTINGS_START+9, b"\x01"), (SETTINGS_START+9, b"\x02"),
                              (0x7bfc, b"\xff"*4), (0x7bfc, b"\0"*4),
                              (SETTINGS_END, b"\x00"), (0x8000, b"\x00")):
            with self.subTest(offset=offset, value=value):
                end = offset+len(value)
                modified = bytearray(backup)
                failed = bytearray(current)
                modified[offset:end] = value
                if not SETTINGS_START <= offset < SETTINGS_END:
                    failed[offset:end] = value
                with self.assertRaisesRegex(ValueError, "requires intact calibration"):
                    recovery_page(modified, failed, failed[:APPLICATION_END])

    def test_application_manifest_and_output_collision(self):
        with TemporaryDirectory() as dirname:
            root = Path(dirname)
            app = bytes(range(256))*(APPLICATION_END//256)
            lines = []
            for i in range(0, len(app), 32):
                row = struct.pack(">BHB", 32, i, 0) + app[i:i+32]
                lines.append(b":" + (row + bytes((-sum(row)&255,))).hex().encode())
            encoded = b"\n".join(lines) + b"\n:00000001FF\n"
            hex_path = root/"application.hex"
            hex_path.write_bytes(encoded)
            metadata = {
                "source_repository": "jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation",
                "application_limit": APPLICATION_END, "reserved_start": APPLICATION_END,
                "hex_sha256": hashlib.sha256(encoded).hexdigest(),
                "application_sha256": hashlib.sha256(app).hexdigest(),
            }
            manifest = root/"BUILD.json"
            manifest.write_text(json.dumps(metadata), encoding="utf-8")
            self.assertEqual(checked_application(hex_path, manifest), app)
            hex_path.write_bytes(encoded + b"\n")
            with self.assertRaisesRegex(ValueError, "does not match"):
                checked_application(hex_path, manifest)
            output = root/"recovery.hex"
            write_new(output, b"original")
            with self.assertRaises(FileExistsError):
                write_new(output, b"replacement")
            self.assertEqual(output.read_bytes(), b"original")
            self.assertEqual(list(root.glob("*.tmp")), [])
