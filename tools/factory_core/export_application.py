#!/usr/bin/env python3
"""Export only the factory-layout application; never read or publish a board backup."""
import argparse
import hashlib
import json
import pathlib
import sys

LIMIT=0x7a00

def encode(data):
    if len(data)!=LIMIT: raise ValueError("Factory application must occupy exactly 0x7A00 bytes")
    def record(address,kind,chunk):
        b=bytes((len(chunk),))+address.to_bytes(2,"big")+bytes((kind,))+chunk
        return ":"+(b+bytes((-sum(b)&255,))).hex().upper()
    return "\n".join([record(i,0,data[i:i+16]) for i in range(0,LIMIT,16)]+[record(0,1,b"")])+"\n"

def decode(text):
    out=bytearray()
    eof=False
    for line in text.splitlines():
        if eof or not line.startswith(":"):raise ValueError("Unexpected record")
        r=bytes.fromhex(line[1:])
        if len(r)<5 or len(r)!=r[0]+5 or sum(r)&255:raise ValueError("Bad HEX checksum or length")
        a=int.from_bytes(r[1:3],"big")
        if r[3]==0:
            if a!=len(out) or a+r[0]>LIMIT:raise ValueError("Noncontiguous or reserved address")
            out.extend(r[4:-1])
        elif r[3]==1 and a==0 and r[0]==0:eof=True
        else:raise ValueError("Unexpected HEX record type")
    if not eof or len(out)!=LIMIT:raise ValueError("Incomplete application")
    return bytes(out)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=pathlib.Path,help="Pinned R02 source directory")
    p.add_argument("elf",type=pathlib.Path)
    p.add_argument("output",type=pathlib.Path)
    p.add_argument("--upstream",required=True)
    p.add_argument("--commit",required=True)
    p.add_argument("--compiler-configuration",default="control-native-lto")
    p.add_argument("--profiled-candidate",action="store_true",help="CI-qualified native trajectory candidate without travel limits")
    p.add_argument("--independent-ramps",action="store_true",help="Primary build includes the qualified ASY1 scheduler")
    a=p.parse_args()
    if a.independent_ramps and not a.profiled_candidate:raise ValueError("Independent ramps require profiled candidate")
    sys.path.insert(0,str(a.source/"tools"))
    from inspect_elf import read_application
    from audit_factory import nm
    image,extent=read_application(a.elf)
    report=json.loads((a.elf.parent/"build_report.json").read_text())
    digest=hashlib.sha256(image).hexdigest()
    if digest!=report["application_sha256"] or extent!=report["loaded_extent_bytes"]:raise ValueError("ELF and build report mismatch")
    hex_text=encode(image)
    if decode(hex_text)!=image:raise ValueError("HEX roundtrip mismatch")
    # Do not create or replace the exported HEX until all verification
    # (including the actual linked memory layout) succeeds.
    hex_bytes=hex_text.encode("ascii")
    manifest={"source_repository":"jackjjh03-cell/OpenSERVO42C-Firmware-Decompilation","upstream_commit":a.upstream,
              "integration_commit":a.commit,"application_sha256":digest,
              "hex_sha256":hashlib.sha256(hex_bytes).hexdigest(),"application_extent":extent,
              "application_limit":LIMIT,"reserved_start":LIMIT,"status":"Factory-derived R02 candidate; physical motor operation unverified"}
    if a.profiled_candidate:
        manifest.update(trajectory_profiles=True, travel_limits=False, compiler_configuration=a.compiler_configuration, control_model_parity=True)
    if a.independent_ramps:manifest["independent_ramps"]=True
    symbols=nm(a.elf)
    stack_top,stack_floor,stack_budget=(symbols[name] for name in ("__stack_top","__stack_floor","__stack_budget"))
    data_start,data_end,bss_start,bss_end=(symbols[name] for name in ("__data_start","__data_end","__bss_start","__bss_end"))
    # The primary RAM-sine overlay moves C globals below the legacy stack.
    # The upper 2560 bytes are fully occupied by the expanded sine table.
    if not (0x20000a54<=data_start<=data_end<=bss_start<=bss_end==stack_floor<stack_top==0x200015f8):
        raise ValueError("Primary linked RAM ranges overlap: "+repr((data_start,data_end,bss_start,bss_end,stack_floor,stack_top)))
    sine_start=symbols["sine_q14"]
    if sine_start!=0x20001600 or sine_start+2560!=0x20002000:
        raise ValueError("Factory sine storage outside its dedicated region")
    if stack_top-stack_floor!=stack_budget or stack_budget<2048:raise ValueError("Linked stack reservation below factory budget")
    manifest.update(resources={"flash_free_bytes":LIMIT-extent,"stack_reserved_bytes":stack_budget,
        "legacy_workspace_bytes":0xa54,"extra_data_bytes":data_end-data_start,
        "extra_bss_bytes":bss_end-bss_start,"sine_table_ram_bytes":2560,
        "ram_after_globals_bytes":sine_start-stack_top,
        "stack_high_water_measured":False})
    # A failed resource check must leave previously published files alone.
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"FACTORY-CORE-R02-application.hex").write_bytes(hex_bytes)
    (a.output/"FACTORY-CORE-BUILD.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(manifest,indent=2))

if __name__=="__main__":main()
