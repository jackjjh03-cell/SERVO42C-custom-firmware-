import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "development/firmware"))
from verify_distribution import validate, REQUIRED
from export_application import encode, LIMIT


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in REQUIRED:
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        app = bytes(LIMIT)
        image = encode(app).encode("ascii")
        (self.root / "firmware/OpenSERVO42C-application.hex").write_bytes(image)
        (self.root / "firmware/BUILD.json").write_text(json.dumps({
            "application_limit": LIMIT, "reserved_start": LIMIT,
            "integration_commit": "example",
            "hex_sha256": hashlib.sha256(image).hexdigest(),
            "application_sha256": hashlib.sha256(app).hexdigest(),
        }))

    def test_valid_package_and_inventory(self):
        validate(self.root, commit="example")
        validate(self.root, commit="example")
        (self.root / "studio/app.py").write_text("# changed")
        with self.assertRaisesRegex(ValueError, "inventory checksum"):
            validate(self.root)

    def test_missing_file(self):
        (self.root / "studio/launcher.py").unlink()
        with self.assertRaisesRegex(ValueError, "Missing package file"):
            validate(self.root)

    def test_corrupt_hex(self):
        (self.root / "firmware/OpenSERVO42C-application.hex").write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "HEX checksum"):
            validate(self.root)

    def test_nested_or_extra_hex(self):
        (self.root / "studio/duplicate.hex").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate(self.root)

    def test_broken_link(self):
        (self.root / "README.md").write_text("[missing](missing.md)")
        with self.assertRaisesRegex(ValueError, "Broken package link"):
            validate(self.root)

    def test_stale_commit(self):
        with self.assertRaisesRegex(ValueError, "another commit"):
            validate(self.root, commit="different")
