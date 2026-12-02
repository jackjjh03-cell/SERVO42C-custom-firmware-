"""PC-owned per-mode profiles; never use reserved motor flash for new storage."""
import json
import os
from tools.factory_core.factory_studio import SETTINGS,TUNING,configuration_values

MODES=("OPEN","FOC","UART")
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

def load(path):
    if not path.exists():return {}
    with path.open(encoding="utf-8") as stream:doc=json.load(stream)
    if not isinstance(doc,dict) or doc.get("schema")!="native-mode-profiles-1" or not isinstance(doc.get("modes"),dict):
        raise ValueError("Invalid local mode profile file")
    if set(doc["modes"])-set(MODES):raise ValueError("Unknown mode")
    return {key:validate_mode(value) for key,value in doc["modes"].items()}

def save(path,profiles):
    if set(profiles)-set(MODES):raise ValueError("Unknown mode")
    doc={"schema":"native-mode-profiles-1","modes":{k:validate_mode(v) for k,v in profiles.items()}}
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
        os.replace(str(temp),str(path))
    finally:
        if temp.exists():temp.unlink()

def apply_mode(client,target,values,baseline,cancel):
    """Only write mode-specific values; never change system protection/EN."""
    values=validate_mode(values)
    client.disabled()
    before=client.report()
    if before[0]!=target:raise ValueError("Active controller mode changed")
    current=capture(configuration_values(before))
    if current!=baseline:raise ValueError("Mode settings changed; reload")
    for key,value in values.items():
        if cancel.is_set():raise ValueError("Mode profile cancelled; output remains disabled")
        if current[key]==value:continue
        if client.query(0)!=target:raise ValueError("Active controller mode changed during profile apply")
        if cancel.is_set():raise ValueError("Mode profile cancelled; output remains disabled")
        if key in SETTINGS:client.write_setting(key,value)
        else:client.write_tuning(key,value)
    if cancel.is_set():raise ValueError("Mode profile cancelled after write; reload settings")
    client.disabled()
    after=client.report()
    if after[0]!=target or capture(configuration_values(after))!=values:
        raise IOError("Mode profile readback differs; output remains disabled")
    return values

def switch(client,target,profiles,cancel,location):
    """Explicit switch only. Save outgoing values before any controller change.
    Never enable output; abort on changed readback or canceled write batch.
    """
    if target not in range(3):raise ValueError("Invalid controller mode")
    if cancel.is_set():raise ValueError("Mode change cancelled")
    client.disabled()
    before=client.report();source=before[0]
    if source not in range(3):raise ValueError("Unknown active mode")
    config=configuration_values(before)
    captured=capture(config)
    local={key:validate_mode(value) for key,value in profiles.items()}
    if MODES[source] not in local:
        local[MODES[source]]=captured
        save(location,local)
    if cancel.is_set():raise ValueError("Mode change cancelled")
    desired=local.get(MODES[target])
    if desired is not None:validate_mode(desired)
    client.select_mode(target)
    if cancel.is_set():raise ValueError("Mode selected; profile application cancelled; output remains disabled")
    if desired is not None:
        fresh=client.report()
        if fresh[0]!=target:raise IOError("Mode readback differs")
        baseline=capture(configuration_values(fresh))
        apply_mode(client,target,desired,baseline,cancel)
    client.disabled()
    return local
