"""Native factory finite-move encoding (offline planning, no serial writes).

The factory UART 0xFD command consumes a signed direction bit, a 7-bit
pulse-per-auxiliary-tick value and a 32-bit relative pulse count. Neither
the physical speed nor winding current is inferred here. The host limits
commissioning increments to one mechanical revolution. This is not a
controller-side travel limit or a guarantee of physical travel.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# Verified firmware finite scheduler limit, including constant-speed moves.
NATIVE_FINITE_MAX_PULSES=102400


class MotionCancelled(ValueError):
    """Operator cancellation observed between native serial transactions."""


def pulses_per_revolution(geometry, microsteps):
    if type(geometry) is not int or geometry not in (25, 50):
        raise ValueError("Factory motor geometry must be 25 or 50")
    if type(microsteps) is not int or not 1 <= microsteps <= 256:
        raise ValueError("Invalid factory microsteps")
    return geometry * 8 * microsteps


def native_pulse_scale(geometry,microsteps):
    """Factory settings.c integer scale, not an ideal microstep fraction."""
    pulses_per_revolution(geometry,microsteps)
    return (8192+microsteps//2)//microsteps

def nominal_encoder_delta(pulses,geometry,microsteps):
    """Rounded displacement estimate; actual ISR also rounds endpoints."""
    if type(pulses) is not int:raise ValueError("Expected integer pulse count")
    scale=native_pulse_scale(geometry,microsteps)
    magnitude=(abs(pulses)*scale+geometry//2)//geometry
    return magnitude if pulses>=0 else -magnitude

def plan_increment(degrees, geometry, microsteps, speed_raw, absolute=False):
    """Return native argument bytes and nominal pulse count; never send."""
    if type(speed_raw) is not int or not 1 <= speed_raw <= 127:
        raise ValueError("Native speed field must be 1–127 pulses per auxiliary tick")
    ppr = pulses_per_revolution(geometry, microsteps)
    try:
        angle = Decimal(str(degrees))
    except InvalidOperation as exc:
        raise ValueError("Enter a finite relative angle") from exc
    limit=NATIVE_FINITE_MAX_PULSES if absolute else ppr
    max_angle=(Decimal(limit)+Decimal("0.5"))*360/ppr if absolute else Decimal(360)
    if not angle.is_finite() or not 0 < abs(angle) <= max_angle:
        raise ValueError("Absolute segment exceeds native pulse limit" if absolute else "Increment must be nonzero and at most 360 degrees")
    count = int((abs(angle) * ppr / 360).to_integral_value(rounding=ROUND_HALF_UP))
    if count == 0:
        raise ValueError("Increment is smaller than one commanded microstep")
    if count>limit:raise ValueError("Finite move exceeds native pulse limit")
    args = bytes((speed_raw | (0x80 if angle > 0 else 0),)) + count.to_bytes(4, "big")
    return args, count


def absolute_increment(delta_counts,geometry,microsteps):
    """Nearest native pulse count for a fresh encoder-coordinate error.

    Convert using the integer factory pulse scale. Returned angle is a
    pulse-domain encoding input, not an independently measured shaft angle.
    A sub-resolution target returns zero pulses, without a motion command.
    """
    ppr=pulses_per_revolution(geometry,microsteps)
    scale=native_pulse_scale(geometry,microsteps)
    if type(delta_counts) is not int or abs(delta_counts)>65536:
        raise ValueError("Absolute increment exceeds one revolution; split the command")
    # Round the exact positive rational to nearest, ties away from zero.
    count=(2*abs(delta_counts)*geometry+scale)//(2*scale)
    if count>ppr:
        raise ValueError("Absolute increment exceeds native commissioning pulse count")
    signed=count if delta_counts>=0 else -count
    angle=Decimal(signed)*360/ppr
    return angle,count,delta_counts-nominal_encoder_delta(signed,geometry,microsteps)


def absolute_pulses(delta_counts,geometry,microsteps):
    """Quantize an absolute encoder displacement once, without a one-turn cap."""
    scale=native_pulse_scale(geometry,microsteps)
    if type(delta_counts) is not int or abs(delta_counts)>0xffffffff:
        raise ValueError("Absolute displacement outside supported coordinate range")
    count=(2*abs(delta_counts)*geometry+scale)//(2*scale)
    return count if delta_counts>=0 else -count

def absolute_segment(pulses,geometry,microsteps):
    """Encode one bounded segment of an already-quantized absolute move."""
    ppr=pulses_per_revolution(geometry,microsteps)
    if type(pulses) is not int or not 0<abs(pulses)<=NATIVE_FINITE_MAX_PULSES:
        raise ValueError("Invalid absolute segment pulse count")
    return Decimal(pulses)*360/ppr
