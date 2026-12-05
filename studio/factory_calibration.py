"""Read only the calibrated LUT from a complete same-board factory capture."""
import struct
from dataclasses import dataclass
from studio.core.inspect_factory_backup import committed_settings, load, inspect

@dataclass(frozen=True)
class FactoryCalibration:
    lut: bytes
    geometry: int
    crc: str

def extract_factory_calibration(data):
    info=inspect(data)
    if not info["vector_plausible"] or not info["lut_structure_plausible"]:
        raise ValueError("Backup lacks valid factory vectors, calibration markers or one-turn LUT.")
    if info["lut_forward_steps"] and info["lut_reverse_steps"]:
        raise ValueError("Factory LUT is not monotonic; cannot import.")
    # The factory ignores interrupted slots that have no committed marker.
    latest=next(committed_settings(data),None)
    if latest is None:
        raise ValueError("No valid factory settings record; motor geometry cannot be established.")
    geometry=struct.unpack_from("<H",latest[1],32)[0]
    if geometry not in (25,50):
        raise ValueError("Unsupported factory motor geometry.")
    return FactoryCalibration(data[0x8000:],geometry,info["lut_crc32"])

def load_factory_calibration(path):
    return extract_factory_calibration(load(path))
