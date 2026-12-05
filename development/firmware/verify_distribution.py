#!/usr/bin/env python3
"""Verify the existing source distribution before it is published."""
import argparse
import hashlib
import json
import pathlib
import re
import sys
from urllib.parse import unquote

from export_application import decode, LIMIT

REQUIRED = (
    "README.md", "LICENSE", "NOTICE.md", "START-HERE.txt",
    "setup_studio.cmd", "start_studio.cmd", "Start Studio.vbs",
    "studio/README.md", "studio/app.py", "studio/launcher.py",
    "studio/requirements.txt", "studio/core/inspect_factory_backup.py", "studio/core/recover_settings.py",
    "studio/core/factory_studio.py", "studio/core/factory_motion.py",
    "studio/core/factory_tuning.py", "studio/core/README.md", "studio/core/__init__.py",
    "firmware/README.md", "firmware/BUILD.json",
    "firmware/OpenSERVO42C-application.hex",
    "docs/factory-candidate-validation.md", "docs/hardware.md",
    "docs/assets/studio-dashboard.png",
)
CHECKSUMS = "SHA256SUMS"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(root, source=None, commit=None):
    root = root.resolve()
    for name in REQUIRED:
        require((root / name).is_file(), "Missing package file: " + name)
    require(not (root / "tools").exists(), "Obsolete tools directory in distribution")
    files = sorted(p for p in root.rglob("*") if p.is_file())
    names = [p.relative_to(root).as_posix() for p in files]
    require([n for n in names if n.lower().endswith(".hex")] ==
            ["firmware/OpenSERVO42C-application.hex"], "Unexpected HEX location or duplicate")
    require(set(n for n in names if n.startswith("firmware/")) == {"firmware/README.md", "firmware/BUILD.json", "firmware/OpenSERVO42C-application.hex"}, "Non-user build outputs in firmware directory")
    for p in files:
        name = p.relative_to(root).as_posix()
        require(not p.is_symlink(), "Symlink in package: " + name)
        require(not any(part in (".git", "__pycache__", ".venv", "tests", "development")
                        for part in p.relative_to(root).parts) and p.suffix != ".pyc",
                "Development cache or test file in package: " + name)
        if p.suffix == ".py":
            compile(p.read_bytes(), name, "exec")
        if p.suffix == ".md":
            for target in re.findall(r"\]\(([^)\s]+)\)", p.read_text(encoding="utf-8")):
                target = unquote(target.split("#", 1)[0])
                if not target or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                    continue
                dest = (p.parent / target).resolve()
                require(root == dest or root in dest.parents, "Link escapes package: " + name)
                require(dest.exists(), "Broken package link: {} -> {}".format(name, target))
    if source is not None:
        source = source.resolve()
        runtime = sorted((source / "studio").rglob("*.py"))
        for original in runtime:
            name = original.relative_to(source)
            require((root / name).is_file() and (root / name).read_bytes() == original.read_bytes(),
                    "Missing or mismatched runtime module: " + str(name))
    m = json.loads((root / "firmware/BUILD.json").read_text(encoding="utf-8"))
    image = (root / "firmware/OpenSERVO42C-application.hex").read_bytes()
    require(m["application_limit"] == m["reserved_start"] == LIMIT, "Invalid application boundary")
    require(m["hex_sha256"] == digest(image), "HEX checksum mismatch")
    require(m["application_sha256"] == digest(decode(image.decode("ascii"))), "Application checksum mismatch")
    if commit is not None:
        require(m["integration_commit"] == commit, "Package built from another commit")
    inventory = "".join("{}  {}\n".format(digest(p.read_bytes()), name)
                        for p, name in zip(files, names) if name != CHECKSUMS)
    checkfile = root / CHECKSUMS
    if checkfile.exists():
        require(checkfile.read_text(encoding="utf-8") == inventory, "Package inventory checksum mismatch")
    else:
        checkfile.write_text(inventory, encoding="utf-8")
    print("PASS: package layout, runtime files, Python syntax, documentation links, HEX and SHA-256 inventory")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=pathlib.Path)
    parser.add_argument("--source", type=pathlib.Path)
    parser.add_argument("--commit")
    args = parser.parse_args()
    try:
        validate(args.root, args.source, args.commit)
    except (ValueError, OSError, SyntaxError, KeyError) as exc:
        print("Package verification failed:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
