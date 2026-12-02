"""Guided offline flash update with the external HDSC ISP application.
No direct erase, write, boot or serial operations are performed by Studio.
"""
import json
import subprocess
from pathlib import Path
from .r02_recovery import verified_application,verify_programmed,digest,CALIBRATED_R02
from tools.inspect_factory_backup import load,inspect
from tools.factory_core.export_application import LIMIT

class FlashSession:
    def __init__(self,firmware_dir=None):
        root=Path(firmware_dir) if firmware_dir else Path(__file__).resolve().parents[1]/"firmware"/"r02-development"
        self.hex_path=root/"R02-application.hex"
        self.raw=self.hex_path.read_bytes()
        self.manifest=json.loads((root/"R02-BUILD.json").read_text(encoding="utf-8"))
        self.app=verified_application(self.raw,self.manifest)
        self.backup=None;self.paths=();self.result=None

    def check_backups(self,first,second):
        self.backup=None;self.paths=();self.result=None
        paths=tuple(Path(p).resolve() for p in (first,second))
        if paths[0]==paths[1]:raise ValueError("Select two separate independent reads")
        a,b=map(load,paths)
        if len(a)!=65536 or a!=b:raise ValueError("Full pre-flash reads differ; stop before programming")
        if not inspect(a)["vector_plausible"]:raise ValueError("Backup has no plausible application vectors")
        known={CALIBRATED_R02,self.manifest.get("factory_application_sha256"),digest(self.app)}
        if digest(a[:LIMIT]) not in known:
            raise ValueError("Unrecognized application layout. Restore and verify the supported same-board stock backup before updating; do not reuse MOTOR/BRINGUP reserved data.")
        self.paths=paths;self.backup=a
        return {"backup_sha256":digest(a),"reserved_sha256":digest(a[LIMIT:]),
                "build":self.manifest.get("integration_commit"),
                "application_already_matches":a[:LIMIT]==self.app}

    def application_path(self):
        if self.backup is None:raise ValueError("Validate both pre-flash backups first")
        if any(load(p)!=self.backup for p in self.paths):
            self.backup=None;self.result=None
            raise ValueError("Pre-flash backup changed on disk; validate again")
        if self.hex_path.read_bytes()!=self.raw:
            raise ValueError("Application file changed; reopen Firmware update")
        return self.hex_path.resolve()

    def verify(self,post):
        self.result=None
        self.application_path()
        path=Path(post).resolve()
        if path in self.paths:raise ValueError("Select a separate post-flash read")
        self.result=verify_programmed(self.backup,self.backup,load(path),self.raw,self.manifest)
        return self.result

def launch_programmer(path):
    exe=Path(path).resolve()
    if exe.suffix.lower()!=".exe" or not exe.is_file():raise ValueError("Select the installed HDSC/XHSC ISP executable")
    # Never assume undocumented CLI switches or transmit an erase/program command.
    return subprocess.Popen([str(exe)],cwd=str(exe.parent),shell=False)
