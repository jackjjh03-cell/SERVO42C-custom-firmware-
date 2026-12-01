"""Manual commands share the Studio serial worker. No independent port."""
import struct
from . import protocol as p, commissioning, profiles
from .client import READ_FORMATS, WRITE_FORMATS, NO_PAYLOAD, DeviceRejected
from .traffic import NAMES

# Managed workflows must keep their Studio state in sync; use existing controls.
MANAGED={p.CAL_START,p.CAL_STEP,p.CAL_STOP,p.LUT_BEGIN,p.LUT_WRITE,p.LUT_FINISH,p.LUT_ABORT,
         p.TEACH_BEGIN,p.TEACH_CAPTURE,p.TEACH_APPLY,p.TEACH_CANCEL,p.TRACE_START,p.TRACE_STOP,p.TRACE_READ}
GROUPS={p.SET_CONFIG:("Protection",p.GET_CONFIG),p.SET_PID:("PID",p.GET_PID),
        p.SET_MOTION:("Motion",p.GET_MOTION),p.SET_DRIVE:("Drive",p.GET_DRIVE),p.SET_LIMITS:("Travel",p.GET_LIMITS)}
WRITES=(set(WRITE_FORMATS)|NO_PAYLOAD)-MANAGED
COMMANDS=tuple(sorted(NAMES()[i] for i in set(READ_FORMATS)|WRITES))

def parse(text):
    tokens=text.replace(","," ").split()
    if not tokens:raise ValueError("Enter a command, e.g. GET_DRIVE or STATUS.")
    names={name:code for code,name in NAMES().items()}
    try:op=names[tokens[0].upper()] if tokens[0].upper() in names else int(tokens[0],0)
    except ValueError:raise ValueError("Unknown command. Use a protocol name, decimal opcode or 0x hex opcode.") from None
    if op in MANAGED:raise ValueError("Use Studio's calibration, LUT, teaching or trace controls for this managed workflow.")
    if op not in READ_FORMATS and op not in WRITES:raise ValueError("Unknown or unsupported manual opcode.")
    try:values=tuple(int(v,0) if v.lower().lstrip("+-").startswith("0x") else int(v,10) for v in tokens[1:])
    except ValueError:raise ValueError("Arguments must be signed decimal or 0x hexadecimal integers.") from None
    if op in READ_FORMATS or op in NO_PAYLOAD:
        if values:raise ValueError("This command takes no arguments.")
    else:
        try:WRITE_FORMATS[op].pack(*values)
        except (struct.error,OverflowError):raise ValueError("Wrong argument count or value outside wire range.") from None
    if op in GROUPS:values=profiles.validate_group(GROUPS[op][0],values)
    if op==p.SELECT_MODE and values[0] not in range(6):raise ValueError("Mode must be 0–5.")
    if op==p.SET_ENABLE_HOLD and values[0] not in (0,1):raise ValueError("Hold must be 0 or 1.")
    return op,values

def execute(client,op,values):
    old=client.traffic_source;client.traffic_source="console"
    try:
        if op in READ_FORMATS:return client.read(op),None,None,None
        if op in GROUPS:
            name,get=GROUPS[op]
            monitor,before,actual=commissioning.configure_verified(client,op,get,*values)
            return actual,monitor,(name,before,actual),None
        if op==p.SAVE_SETTINGS:
            generation=commissioning.save(client)
            return ("saved generation",generation),(client.status(),client.run_status()),None,None
        if op in (p.SELECT_MODE,p.ACK,p.CONFIRM_REFERENCE):
            monitor=commissioning.configure(client,op,*values)
        else:
            # Explicit native command, no implicit ARM, release, or retry.
            client.write(op,*values)
            monitor=client.status(),client.run_status()
        return ("OK",),monitor,None,None
    except (DeviceRejected,ValueError) as exc:
        client.log("ERROR",op,note=str(exc),error=True)
        return None,None,None,str(exc)
    finally:client.traffic_source=old
