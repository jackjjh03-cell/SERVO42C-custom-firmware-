"""Offline native R02 recovery: preserve the complete factory reserved region.

No programmer or serial operations. A valid image is not evidence of safe
motor behavior. Original saved mode, current, EN and startup motion persist.
"""
import hashlib
import json
from pathlib import Path
from tools.factory_core.export_application import decode, LIMIT
from tools.inspect_factory_backup import load, inspect, parse_hex
from .recovery_image import encode_hex

UPSTREAM="8b8e51611a0a497b6cec638fbcdfb0de16a47391"
CALIBRATED_R02="c35fb73952e6c90da40f493aa45f01e2193b51efd2bfe0d5e32d0694b3dd152b"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def make_native_image(first,second,application_hex,manifest):
    if len(first)!=65536 or first!=second:
        raise ValueError("Two complete independent reads of the same board must match exactly")
    if (manifest.get("upstream_commit")!=UPSTREAM or manifest.get("application_limit")!=LIMIT
        or manifest.get("reserved_start")!=LIMIT or manifest.get("control_model_parity") is not True
        or manifest.get("travel_limits") is not False):
        raise ValueError("Not a matched native R02 build manifest")
    if digest(application_hex)!=manifest.get("hex_sha256"):
        raise ValueError("Application HEX does not match its manifest")
    app=decode(application_hex.decode("ascii"))
    if digest(app)!=manifest.get("application_sha256"):
        raise ValueError("Application bytes do not match manifest")
    known={CALIBRATED_R02,manifest.get("factory_application_sha256"),digest(app)}
    if digest(first[:LIMIT]) not in known:
        raise ValueError("Backup application is not the exact stock reference, calibrated baseline or matching R02 build; never reuse MOTOR/BRINGUP data")
    report=inspect(first)
    if not report["vector_plausible"] or not report["lut_structure_plausible"]:
        raise ValueError("Backup does not contain a structurally valid factory calibration")
    image=app+first[LIMIT:]
    encoded=encode_hex(image)
    if parse_hex(encoded)!=image or image[LIMIT:]!=first[LIMIT:]:
        raise ValueError("Recovery verification failed")
    return encoded,{"application_sha256":digest(app),"reserved_sha256":digest(first[LIMIT:]),
                    "image_sha256":digest(image),"integration_commit":manifest.get("integration_commit")}

def prepare_native_image(first_path,second_path,output_path,firmware_dir=None):
    first_path,second_path,output_path=map(Path,(first_path,second_path,output_path))
    if first_path.resolve()==second_path.resolve():
        raise ValueError("Select two separate independently read backup files")
    if output_path.exists() or output_path.resolve() in (first_path.resolve(),second_path.resolve()):
        raise ValueError("Choose a new output filename; never overwrite a backup")
    root=Path(firmware_dir) if firmware_dir else Path(__file__).resolve().parents[1]/"firmware"/"r02-development"
    raw=(root/"R02-application.hex").read_bytes()
    manifest=json.loads((root/"R02-BUILD.json").read_text(encoding="utf-8"))
    encoded,result=make_native_image(load(first_path),load(second_path),raw,manifest)
    with output_path.open("xb") as stream:stream.write(encoded)
    return result
