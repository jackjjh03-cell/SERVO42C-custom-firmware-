"""Reversible presentation of native integer settings. No serial I/O."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

# raw * numerator / denominator is the displayed quantity.
# Current and ADC cutoffs intentionally have no amperage conversion.
FIELDS={
 ("Drive",1):("Encoder jump limit (° / sample)",360,65536),
 ("Drive",3):("Current-loop gain (×)",1,2048),
 ("Drive",4):("Maximum PWM duty (%)",100,1200),
 ("Motion",0):("Maximum speed (RPM)",60,65536),
 ("Motion",1):("Acceleration (RPM/s)",60,65536),
 ("Motion",2):("Deceleration (RPM/s)",60,65536),
 ("Motion",3):("Jerk (RPM/s²)",60,65536),
 ("Protection",0):("Following error limit (°)",360,65536),
 ("Protection",1):("Stall error (°)",360,65536),
 ("Protection",2):("Stall speed (RPM)",60,65536),
 ("Protection",3):("Stall load (%)",1,10),
 ("PID",0):("Proportional gain (Kp)",1,4096),
 ("PID",1):("Integral gain (Ki)",1,4096),
 ("PID",2):("Derivative gain (Kd)",1,4096),
 ("PID",3):("Stationary deadband (°)",360,65536),
 ("Travel",0):("Minimum position (rev)",1,65536),
 ("Travel",1):("Maximum position (rev)",1,65536),
}

def display(key,raw):
    if raw=="" or raw is None:return ""
    _,n,d=FIELDS[key]
    with localcontext() as ctx:
        ctx.prec=50
        return format((Decimal(int(raw))*n/d).quantize(Decimal("0.000001"),rounding=ROUND_HALF_UP),"f").rstrip("0").rstrip(".") or "0"

def native(key,value):
    if not isinstance(value,str) or not value or len(value)>64:raise ValueError("Enter a finite number.")
    _,n,d=FIELDS[key]
    try:
        with localcontext() as ctx:
            ctx.prec=80
            v=Decimal(value)
            if not v.is_finite() or v.copy_abs()>Decimal("1000000000000"):raise ValueError("Number outside supported range.")
            raw=int((v*d/n).to_integral_value(rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError("Enter a finite number.") from None
    if not -(2**31)<=raw<=2**32-1:raise ValueError("Number outside supported range.")
    if v and not raw:raise ValueError("Nonzero value rounds to zero native units.")
    return raw
