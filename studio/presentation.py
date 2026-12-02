"""Presentation helpers; no serial operations or persistent machine settings."""
from . import units

MODE_LABELS=("FOC · Step/Dir","UART · Position","UART · Velocity","UART · Jog","UART · Torque","OPEN · Step/Dir")
MODE_FAMILIES=("FOC","OPEN","UART")
UART_MODES=("Position","Velocity","Jog","Torque")
MODE_DESCRIPTIONS={
    "FOC":"External STEP/DIR with closed-loop position correction.",
    "OPEN":"External STEP/DIR with a commanded field; encoder/electrical safety monitoring retained.",
    "UART":"Studio or a serial host commands motion. Select a motion function below.",
}

def mode_id(family, uart_mode="Position"):
    if family=="FOC":return 0
    if family=="OPEN":return 5
    if family=="UART" and uart_mode in UART_MODES:return 1+UART_MODES.index(uart_mode)
    raise ValueError("Select a valid operating mode.")

def mode_selection(value):
    if value==0:return "FOC","Position"
    if value==5:return "OPEN","Position"
    if 1<=value<=4:return "UART",UART_MODES[value-1]
    raise ValueError("Unknown controller operating mode.")

def visible_motion_rows(mode):
    return {0:(),5:(),1:(2,7,8),2:(3,6,7),3:(3,4,6,7),4:(4,5,6)}[mode]


def drive_summary(microsteps, geometry, travel):
    try:
        microsteps=int(microsteps);geometry=int(geometry)
        if not 1<=microsteps<=256 or geometry not in (25,50):
            raise ValueError()
    except (ValueError,TypeError):
        return "Read or enter valid microsteps and motor step angle."
    pulses=geometry*8*microsteps
    result="Editor values: {:,} pulses per motor revolution".format(pulses)
    if travel:
        try:
            mm=units.scale("Millimeters",travel)*65536
            result+="  |  {:,.4f} steps/mm".format(pulses/mm)
        except ValueError:
            result+="  |  Enter valid travel (mm/rev)"
    else:
        result+="  |  Enter travel (mm/rev) on Dashboard to calculate steps/mm"
    return result


def metric_values(status, unit, lead):
    factor=units.scale(unit,lead)
    suffix={"Counts":"ct","Degrees":"°","Revolutions":"rev","Millimeters":"mm","Inches":"in"}[unit]
    def pos(count):
        return "{:,.0f} {}".format(count,suffix) if unit=="Counts" else "{:,.3f} {}".format(count*factor,suffix)
    return (pos(status["actual"]),pos(status["target"]),pos(status["target"]-status["actual"]),
            "{:,.1f} rpm".format(status["speed_counts_s"]*60/65536),"{:.1f}%".format(status["load_permille"]/10))


def relative_target(status, run, delta, deadband=0):
    if status["state"]!=2 or status["mode"]!=1 or status["faults"] or status["position_lost"] or run["flags"]&35!=35:
        raise ValueError("Relative moves require armed Position mode, active EN and a valid reference.")
    if status["speed_counts_s"] or abs(status["actual"]-status["target"])>deadband:
        raise ValueError("Wait until the motor is stationary at its target.")
    target=status["actual"]+delta
    if not -(2**31)<=target<=2**31-1:
        raise ValueError("Relative target exceeds controller position range.")
    return target
