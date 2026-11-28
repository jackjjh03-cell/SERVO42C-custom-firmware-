"""Presentation helpers; no serial operations or persistent machine settings."""
from . import units

MODE_LABELS=("Closed-loop Step/Dir","Position","Velocity","Jog","Torque","Open-loop Step/Dir")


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


def relative_target(status, run, delta):
    if status["state"]!=2 or status["mode"]!=1 or status["faults"] or status["position_lost"] or run["flags"]&35!=35:
        raise ValueError("Relative moves require armed Position mode, active EN and a valid reference.")
    if status["speed_counts_s"] or status["actual"]!=status["target"]:
        raise ValueError("Wait until the motor is stationary at its target.")
    target=status["actual"]+delta
    if not -(2**31)<=target<=2**31-1:
        raise ValueError("Relative target exceeds controller position range.")
    return target
