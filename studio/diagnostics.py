"""Read-only support report. No retries or configuration changes."""
from . import protocol as p
from .client import DeviceRejected, LinkError, STATUS_FIELDS, RUN_FIELDS
from . import visuals

READS = (
    ("Firmware version/capabilities",p.HELLO,("major","minor","patch","capabilities")),
    ("Status",p.STATUS,STATUS_FIELDS),
    ("Runtime",p.GET_RUN,RUN_FIELDS),
    ("Hardware",p.GET_BENCH,p.BENCH_FIELDS),
    ("Drive",p.GET_DRIVE,("microsteps","max_encoder_delta","phase_current_raw","current_gain_q11","pwm_compare_limit","geometry","reverse","trip_current_raw","enable_active_high")),
    ("Storage",p.GET_STORAGE,("loaded","enable_active_high","generation")),
    ("Travel limits",p.GET_LIMITS,("minimum","maximum","enabled")),
    ("Calibration structure",p.GET_CALIBRATION,("winding","maximum_jump","forward","reverse","flat","flags")),
    ("Sweep",p.CAL_STATUS,("index","raw_angle","flags")),
    ("LUT journal",p.LUT_STATUS,("written_halfwords","upload_active","state")),
    ("Calibration readiness mask",p.CAL_READINESS,("blockers","phase_limit")),
    ("Timing",p.GET_TIMING,("current_peak","current_overruns","position_peak","position_overruns","command_peak","command_overruns")),
)

def collect(client,current=0):
    lines=[];readings={}
    for name,opcode,fields in READS:
        try:
            values=client.read(opcode)
        except DeviceRejected as exc:
            lines.append("{}: {}".format(name,exc))
            continue
        except LinkError as exc:
            lines.append("{}: {}. Further reads stopped.".format(name,exc))
            break
        readings[opcode]=values
        lines.append("{}: {}".format(name,", ".join("{}={}".format(k,v) for k,v in zip(fields,values))))
        if opcode==p.GET_BENCH:
            flags=values[-1]
            lines.append("Hardware flags: raw_valid={}, calibrated_valid={}, EN_pin_high={}, ADC_valid={}".format(bool(flags&2),bool(flags&1),bool(flags&4),bool(flags&8)))
    if p.CAL_READINESS in readings:
        mask,limit=readings[p.CAL_READINESS]
        lines.extend(("", "Calibration readiness (firmware):",visuals.checks_text(visuals.firmware_checks(mask,limit,current))))
    else:
        lines.extend(("", "Calibration readiness: unavailable (old firmware or failed read)."))
    return "\n".join(lines)
