"""PC-owned per-mode profiles; never use reserved motor flash for new storage."""
import json
import os
from studio.core.factory_studio import SETTINGS,TUNING,configuration_values

MODES=("OPEN","FOC","UART")
_UNCHECKED=object()
MODE_KEYS=("Current index (0–12)",)+tuple(TUNING)
SYSTEM_KEYS=tuple(k for k in SETTINGS if k not in MODE_KEYS)

def validate_mode(values):
    if not isinstance(values,dict) or set(values)!=set(MODE_KEYS):
        raise ValueError("Incomplete mode profile")
    for key,val in values.items():
        hi=12 if key in SETTINGS else 1200 if TUNING[key][0]==0xa5 else 65535
        if type(val) is not int or not 0<=val<=hi:raise ValueError("Invalid "+key)
    return dict(values)

def factory_defaults():
    # Pinned factory/include/defaults.h, upstream 8b8e5161.
    # These are shared native defaults, not different motor tunes by mode.
    return validate_mode({
        "Current index (0–12)":6,
        "Kp raw":1638,"Ki raw":1,"Kd raw":1638,
        "Current-loop gain raw (factory Q11 / ACC)":286,
        "PWM limit raw":1080,
    })

def capture(config):
    return validate_mode({key:config[key] for key in MODE_KEYS})

def export_text(name,values):
    if name not in MODES:raise ValueError("Unknown mode")
    return json.dumps({"schema":"native-mode-profile-1","mode":name,"settings":validate_mode(values)},indent=2)+"\n"

def parse_export(text,name):
    if len(text)>16384:raise ValueError("Profile file too large")
    doc=json.loads(text)
    if not isinstance(doc,dict) or set(doc)!={"schema","mode","settings"} or doc["schema"]!="native-mode-profile-1":
        raise ValueError("Not a Studio mode profile")
    if name not in MODES or doc["mode"]!=name:
        raise ValueError("Open the matching "+str(doc["mode"])+" tab to import this profile")
    return validate_mode(doc["settings"])

def load(path):
    if not path.exists():return {}
    with path.open(encoding="utf-8") as stream:doc=json.load(stream)
    if not isinstance(doc,dict) or doc.get("schema")!="native-mode-profiles-1" or not isinstance(doc.get("modes"),dict):
        raise ValueError("Invalid local mode profile file")
    if set(doc["modes"])-set(MODES):raise ValueError("Unknown mode")
    return {key:validate_mode(value) for key,value in doc["modes"].items()}

def save(path,profiles,expected=_UNCHECKED):
    # Never overwrite an unreadable existing file. An expected snapshot
    # also detects changes made since the editor opened.
    current=load(path)
    if expected is not _UNCHECKED and current!=expected:
        raise ValueError("Local restore profiles changed on disk; reconnect to reload")
    if set(profiles)-set(MODES):raise ValueError("Unknown mode")
    doc={"schema":"native-mode-profiles-1","modes":{k:validate_mode(v) for k,v in profiles.items()}}
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
        os.replace(str(temp),str(path))
    finally:
        if temp.exists():temp.unlink()

def validate_name(name,existing):
    if not isinstance(name,str):raise ValueError("Enter a profile name")
    name=name.strip()
    if not 1<=len(name)<=48 or any(ord(c)<32 for c in name):raise ValueError("Profile name must contain 1–48 printable characters")
    if name.casefold() in {k.casefold() for k in existing}:raise ValueError("A profile with that name already exists")
    return name

def copy_library(library):
    if set(library)!=set(MODES):raise ValueError("Invalid mode library")
    result={}
    for mode in MODES:
        if not isinstance(library[mode],dict) or len(library[mode])>256:raise ValueError("Invalid profile library size")
        result[mode]={}
        for name,values in library[mode].items():
            name=validate_name(name,result[mode]);result[mode][name]=validate_mode(values)
    return result

def load_library(path,legacy=None):
    if not path.exists():
        return copy_library({mode:{"Previous profile":legacy[mode]} if legacy and mode in legacy else {"Default":factory_defaults()} for mode in MODES})
    with path.open(encoding="utf-8") as stream:doc=json.loads(stream.read(1048577))
    if not isinstance(doc,dict) or set(doc)!={"schema","modes"} or doc["schema"]!="named-mode-profiles-1":
        raise ValueError("Invalid named profile file")
    library=copy_library(doc["modes"])
    for mode in MODES:
        if not library[mode]:library[mode]["Default"]=factory_defaults()
    return library

def save_library(path,library,expected=_UNCHECKED):
    # A missing file can be migrated from legacy profiles, but an existing
    # malformed file is not an empty library.
    if path.exists():
        current=load_library(path)
        if expected is not _UNCHECKED and current!=expected:
            raise ValueError("Named profiles changed on disk; reconnect to reload")
    doc={"schema":"named-mode-profiles-1","modes":copy_library(library)}
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
        os.replace(str(temp),str(path))
    finally:
        if temp.exists():temp.unlink()

def read_active_mode(client,cancel):
    """Only the six editable mode values plus mode identity are needed.
    Do not wait for unrelated diagnostics before a disabled settings write.
    """
    fields=(0,SETTINGS[MODE_KEYS[0]][3])+tuple(v[1] for v in TUNING.values())
    data={}
    for field in fields:
        if cancel.is_set():raise ValueError("Mode profile read cancelled")
        data[field]=client.query(field)
    if cancel.is_set():raise ValueError("Mode profile read cancelled")
    mode=client.query(0)
    if mode!=data[0] or mode not in range(3):
        raise ValueError("Active controller mode changed during read")
    if cancel.is_set():raise ValueError("Mode profile read cancelled")
    current=data[SETTINGS[MODE_KEYS[0]][3]]
    if not 0<=current<=2400 or current%200:raise ValueError("Invalid factory Ma readback")
    values={MODE_KEYS[0]:current//200}
    values.update({key:data[v[1]] for key,v in TUNING.items()})
    return mode,validate_mode(values)

def apply_mode(client,target,values,baseline,cancel,progress=None):
    """Only write mode-specific values; never change system protection/EN."""
    values=validate_mode(values)
    client.disabled()
    active,current=read_active_mode(client,cancel)
    if active!=target:raise ValueError("Active controller mode changed")
    if current!=baseline:raise ValueError("Mode settings changed; reload")
    changed=[(key,value) for key,value in values.items() if current[key]!=value]
    expected=dict(current)
    for i,(key,value) in enumerate(changed):
        if cancel.is_set():raise ValueError("Mode profile cancelled; output remains disabled")
        if progress:progress("Writing "+key,i,len(changed))
        active,actual=read_active_mode(client,cancel)
        if active!=target:raise ValueError("Active controller mode changed during profile apply")
        if actual!=expected:raise ValueError("Native profile settings changed during apply; reload")
        if cancel.is_set():raise ValueError("Mode profile cancelled; output remains disabled")
        if key in SETTINGS:client.write_setting(key,value)
        else:client.write_tuning(key,value)
        expected[key]=value
        if progress:progress("Verified "+key,i+1,len(changed))
    if progress:progress("Reading complete profile")
    if cancel.is_set():raise ValueError("Mode profile cancelled after write; reload settings")
    client.disabled()
    active,after=read_active_mode(client,cancel)
    if active!=target or after!=values:
        raise IOError("Mode profile readback differs; output remains disabled")
    return values

def preflight(target,profiles,location,cancel):
    """Reject invalid or stale local profiles before any motor shutdown."""
    if target not in range(3):raise ValueError("Invalid controller mode")
    if cancel.is_set():raise ValueError("Mode change cancelled")
    local={key:validate_mode(value) for key,value in profiles.items()}
    if load(location)!=local and location.exists():
        raise ValueError("Local restore profiles changed on disk; reconnect to reload")
    return local

def switch(client,target,profiles,cancel,location,progress=None):
    """Explicit switch only. Save outgoing values before any controller change.
    Never enable output; abort on changed readback or canceled write batch.
    """
    local=preflight(target,profiles,location,cancel)
    client.disabled()
    source,captured=read_active_mode(client,cancel)
    # Recheck after reading the controller, before changing persistent state.
    local=preflight(target,profiles,location,cancel)
    if MODES[source] not in local:
        original=dict(local)
        local[MODES[source]]=captured
        save(location,local,expected=original if location.exists() else {})
    if cancel.is_set():raise ValueError("Mode change cancelled")
    desired=local.get(MODES[target])
    if desired is not None:validate_mode(desired)
    if progress:progress("Selecting "+MODES[target])
    client.select_mode(target)
    if cancel.is_set():raise ValueError("Mode selected; profile application cancelled; output remains disabled")
    if desired is not None:
        active,baseline=read_active_mode(client,cancel)
        if active!=target:raise IOError("Mode readback differs")
        apply_mode(client,target,desired,baseline,cancel,progress)
    client.disabled()
    return local
