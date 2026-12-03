"""Portable saved knot records, not a firmware flash image.

Geometry and a user-supplied assembly identifier are provenance aids only.
A file cannot prove that the magnet alignment or physical assembly matches.
"""
import hashlib
import json
import struct

SCHEMA="servo42c-calibration-knots-1"

def validate_knots(knots):
    if not isinstance(knots,(tuple,list)) or len(knots)!=200:
        raise ValueError("Expected exactly 200 calibration records.")
    if any(type(value) is not int or not 0<=value<16384 for value in knots):
        raise ValueError("Calibration records must be 14-bit integers.")
    # Reject duplicate points and sequences that do not trace exactly
    # one revolution in either direction. Never repair input silently.
    steps=[((b-a+8192)%16384)-8192 for a,b in zip(knots,knots[1:]+knots[:1])]
    if any(step in (0,-8192) for step in steps) or not (all(step>0 for step in steps) or all(step<0 for step in steps)) or abs(sum(steps))!=16384:
        raise ValueError("Calibration points do not form a monotonic one-turn map.")
    return list(knots)

def checksum(knots,geometry,assembly):
    data=struct.pack("<H200H",geometry,*knots)+assembly.encode("utf-8")
    return hashlib.sha256(data).hexdigest()

def document(knots,geometry,assembly):
    values=validate_knots(knots)
    if type(geometry) is not int or geometry not in (25,50):
        raise ValueError("Read supported motor geometry before saving.")
    if not isinstance(assembly,str) or not assembly.strip() or len(assembly)>120 or any(ord(c)<32 for c in assembly):
        raise ValueError("Enter a unique controller/motor assembly label.")
    assembly=assembly.strip()
    return {"schema":SCHEMA,"assembly":assembly,"geometry":geometry,
            "knots":values,"sha256":checksum(values,geometry,assembly)}

def encode(knots,geometry,assembly):
    return json.dumps(document(knots,geometry,assembly),indent=2)+"\n"

def decode(text):
    if not isinstance(text,str) or len(text)>32768:raise ValueError("Invalid calibration file size.")
    data=json.loads(text)
    if not isinstance(data,dict) or set(data)!={"schema","assembly","geometry","knots","sha256"} or data["schema"]!=SCHEMA:
        raise ValueError("Not a Studio calibration archive.")
    clean=document(data["knots"],data["geometry"],data["assembly"])
    if clean!=data:raise ValueError("Calibration archive checksum or fields do not match.")
    return clean
