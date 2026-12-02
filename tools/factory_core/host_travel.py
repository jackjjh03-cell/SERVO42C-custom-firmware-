"""Session-only command envelope, never a hardware safety limit."""
from dataclasses import dataclass

MARGIN=365  # approximately 2 degrees, fixed nominal command clearance

def signed48(value):
    return ((value+(1<<47))&((1<<48)-1))-(1<<47)

@dataclass(frozen=True)
class TravelWindow:
    lower:int
    upper:int
    def __post_init__(self):
        if (type(self.lower) is not int or type(self.upper) is not int or
                not -(1<<47)<=self.lower<self.upper<(1<<47) or
                self.upper-self.lower<=2*MARGIN or self.upper-self.lower>1<<30):
            raise ValueError("Endpoints must be ordered, more than 4 degrees apart, and within 16384 revolutions")
    def check(self,position,pulses,ppr,direction):
        if type(position) is not int or type(pulses) is not int or type(ppr) is not int or pulses<1 or ppr<1 or direction not in (-1,1):
            raise ValueError("Invalid fresh position or pulse geometry")
        delta=(pulses*65536+ppr-1)//ppr
        target=position+direction*delta
        if not self.lower<=position<=self.upper:
            raise ValueError("Outside taught travel window; release and manually reposition")
        if not self.lower+MARGIN<=target<=self.upper-MARGIN:
            raise ValueError("Requested move exceeds taught travel window (2-degree command margin)")
        return target
