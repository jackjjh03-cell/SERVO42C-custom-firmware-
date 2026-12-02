"""PC-only named executable motion presets; no controller IO."""
import json
import math
import os
from .motion_plan import CURVES, native_plan

DEFAULT={"distance":10.0,"rate":1,"curve":"Trapezoid","ramp":6}
_UNCHECKED=object()

def validate(value):
    if not isinstance(value,dict) or set(value) not in (set(DEFAULT),set(DEFAULT)|{"decel"}):
        raise ValueError("Incomplete native motion preset")
    d=value["distance"]
    if type(d) not in (int,float) or not math.isfinite(d) or not .001<=d<=360:
        raise ValueError("Distance must be 0.001–360 degrees")
    for key,lo,hi in (("rate",1,127),("ramp",0,12)):
        if type(value[key]) is not int or not lo<=value[key]<=hi:
            raise ValueError("Invalid native "+key)
    if "decel" in value and (type(value["decel"]) is not int or not 0<=value["decel"]<=12):
        raise ValueError("Invalid native deceleration exponent")
    if value["curve"] not in CURVES:
        raise ValueError("Unsupported motion curve")
    return dict(value)

def validate_name(name,existing):
    if not isinstance(name,str):raise ValueError("Enter a preset name")
    name=name.strip()
    if not 1<=len(name)<=48 or any(not c.isprintable() for c in name):
        raise ValueError("Use 1–48 printable characters")
    if name.casefold() in {k.casefold() for k in existing}:
        raise ValueError("Preset name already exists")
    return name

def validate_library(values):
    if not isinstance(values,dict) or len(values)>128:
        raise ValueError("Invalid motion preset library")
    result={}
    for name,value in values.items():
        key=validate_name(name,result)
        result[key]=validate(value)
    return result

def load(path):
    if not path.exists():return {}
    with path.open(encoding="utf-8") as stream:doc=json.loads(stream.read(131073))
    if not isinstance(doc,dict) or set(doc)!={"schema","presets"} or doc["schema"]!="native-motion-presets-1":
        raise ValueError("Invalid motion preset file")
    return validate_library(doc["presets"])

def save(path,values,expected=_UNCHECKED):
    current=load(path)
    if expected is not _UNCHECKED and current!=expected:
        raise ValueError("Motion presets changed on disk; reopen Studio to reload")
    doc={"schema":"native-motion-presets-1","presets":validate_library(values)}
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
        os.replace(str(temp),str(path))
    finally:
        if temp.exists():temp.unlink()

def preview(value,geometry,microsteps,direction=1):
    value=validate(value)
    if direction not in (-1,1):raise ValueError("Invalid direction")
    return native_plan(direction*value["distance"],geometry,microsteps,value["rate"],value["curve"],value["ramp"],value.get("decel"))
