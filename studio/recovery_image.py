"""Offline same-board recovery image. No serial or programmer calls.

Requires known-good original complete factory flash capture and unchanged motor/
magnet. Keep private: factory identity and calibration are copied unchanged.
"""
import hashlib
import struct
from pathlib import Path
from . import protocol as p, profiles
from .factory_calibration import extract_factory_calibration
from tools.inspect_factory_backup import load,parse_hex

APP_END=0x7600
FACTORY_START=0x7a00
SLOT_SIZE=512

def settings_record(groups,crc,generation):
    groups=profiles.validate(groups)
    # Native settings.c v3: header, protection, PID, motion, travel, drive,
    # CRC32 / calibration state / mode, CRC16, committed marker.
    body=struct.pack("<IHHI",0x3156534f,3,100,generation)
    for name,fmt in (("Protection",p.CONFIG),("PID",p.PID_CONFIG),("Motion",p.MOTION_CONFIG),("Travel",p.LIMITS_DATA),("Drive",p.DRIVE_DATA)):
        body+=fmt.pack(*groups[name])
    body+=struct.pack("<IBB",crc,2,3)
    if len(body)!=96:raise ValueError("Settings ABI mismatch")
    return body+struct.pack("<HH",p.crc16(body),0xa55a)

def make_image(factory,application,current):
    calibration=extract_factory_calibration(factory)
    if len(application)!=APP_END:raise ValueError("Application outside expected region")
    sp,reset=struct.unpack_from("<II",application)
    if not (0x20000000<sp<=0x20002000 and sp%4==0 and reset&1 and 192<reset<APP_END):
        raise ValueError("Invalid application vectors")
    groups={
        "Protection":(4096,2048,100,800,100,100,0),
        "PID":(4096,0,0,2,8000),
        "Motion":(10000,30000,15000,60000,1),
        "Travel":(-2147483648,2147483647,0),
        "Drive":(16,1000,current,286,300,calibration.geometry,0,600,2),
    }
    records=b"".join(settings_record(groups,int(calibration.crc,16),i).ljust(SLOT_SIZE,b"\xff") for i in (1,2))
    image=application+records+factory[FACTORY_START:]
    if len(image)!=65536 or image[FACTORY_START:]!=factory[FACTORY_START:]:raise ValueError("Recovery layout mismatch")
    return image,{"lut_crc":calibration.crc,"geometry":calibration.geometry,"sha256":hashlib.sha256(image).hexdigest()}

def encode_hex(image):
    def record(address,kind,payload):
        raw=bytes([len(payload),address>>8,address&255,kind])+payload
        return ":"+(raw+bytes([-sum(raw)&255])).hex().upper()
    if len(image)!=65536:raise ValueError("Expected 64 KiB")
    return ("\n".join(record(a,0,image[a:a+16]) for a in range(0,65536,16))+"\n:00000001FF\n").encode("ascii")

def prepare_image_file(backup_path,output_path,current,firmware_dir=None):
    root=Path(firmware_dir) if firmware_dir is not None else Path(__file__).resolve().parents[1]/"firmware"
    backup_path=Path(backup_path);output_path=Path(output_path)
    if output_path.resolve()==backup_path.resolve():raise ValueError("Never overwrite original backup")
    if output_path.exists():raise ValueError("Choose a new output filename")
    name="MOTOR-development.hex"
    raw=(root/name).read_bytes()
    checksums=dict((parts[1],parts[0]) for line in (root/"SHA256SUMS.txt").read_text().splitlines() if len(parts:=line.split())==2)
    if hashlib.sha256(raw).hexdigest()!=checksums.get(name):raise ValueError("Bundled MOTOR HEX checksum mismatch; obtain matching published project")
    application=parse_hex(raw,APP_END,False)
    image,result=make_image(load(backup_path),application,current)
    encoded=encode_hex(image)
    if parse_hex(encoded)!=image:raise ValueError("Encoded HEX verification failed")
    with output_path.open("xb") as out:out.write(encoded)
    return result
