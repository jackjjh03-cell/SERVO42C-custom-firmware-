"""Bounded 1:1 following of two controllers' measured shaft positions."""
import time
from typing import NamedTuple

from .absolute_motion import uart_hold_state
from .core.factory_motion import absolute_pulses, absolute_segment, native_pulse_scale, nominal_encoder_delta
from .core.factory_studio import signed_delta48

MAX_SAMPLE_AGE = 1.0
MAX_ERROR = 8192                 # 45 mechanical degrees
MAX_CORRECTION = 910             # below 5 mechanical degrees
DEADBAND = 364                   # approximately 2 mechanical degrees
SETTLE_DWELL = 0.15
SETTLE_TIMEOUT = 3.0


class Feedback(NamedTuple):
    stamp: float
    position: int
    reference: tuple


class Correction(NamedTuple):
    pulses: int
    start: int
    expires: float


def feedback(snapshot, now, label):
    if not snapshot or not snapshot.get("verified") or snapshot.get("warnings") or snapshot.get("cal_busy"):
        raise ValueError(label + " readback unavailable")
    data = snapshot["data"]
    sample = snapshot.get("sample")
    if (snapshot.get("owner") != 1 or snapshot.get("storage") != 0 or snapshot.get("calibration") != 0
        or data.get(0) not in (1,2) or data.get(5) not in (0,1)
        or any(data.get(i) != 0 for i in (26,34,39)) or any(data.get(i) != 1 for i in (35,36,37))):
        raise ValueError(label + " needs owned FOC/UART with healthy calibration and startup")
    if sample is None or not 0 <= now - sample[0] < MAX_SAMPLE_AGE:
        raise ValueError(label + " encoder feedback is stale")
    # Ownership also changes when an otherwise healthy board restarts. A
    # deliberate change of reference, mode, or drive state ends following.
    reference = (data[0], data[5], data[3], data[11], data[24], snapshot["inhibit"], snapshot.get("display_origin"))
    return Feedback(*sample,reference)


def small_following_error(snapshot):
    value = snapshot["data"].get(27)
    return value is not None and abs((value + 2**31) % 2**32 - 2**31) <= DEADBAND


class PositionFollow:
    def __init__(self, leader, follower, reverse, now):
        self.leader = feedback(leader,now,"Leader")
        self.follower = feedback(follower,now,"Follower")
        if not uart_hold_state(follower,True) or not small_following_error(follower):
            raise ValueError("Enable the follower in protected, idle UART hold first")
        direction, microsteps, geometry = self.follower.reference[1:4]
        self.geometry = (geometry,microsteps)
        self.direction = direction
        leader_reversed = leader.get("direction_capable") and self.leader.reference[1] == 1
        follower_reversed = follower.get("direction_capable") and direction == 1
        self.sign = -1 if bool(reverse) ^ bool(leader_reversed) ^ bool(follower_reversed) else 1
        scale = native_pulse_scale(*self.geometry)
        self.max_pulses = MAX_CORRECTION*geometry//scale
        self.pending = None
        self.move_deadline = 0.0
        self.settled_since = None

    def correction(self, leader, follower, now):
        reference = feedback(leader,now,"Leader")
        actual = feedback(follower,now,"Follower")
        if (reference.reference,actual.reference) != (self.leader.reference,self.follower.reference):
            raise ValueError("Controller direction, reference or enable state changed")
        if not uart_hold_state(follower,True,motion_states=(0,2)):
            raise ValueError("Follower output or motion state changed")
        if self.pending is None and follower["data"][25]:
            raise ValueError("Unexpected follower motion")
        if self.pending is None and not small_following_error(follower):
            raise ValueError("Follower position hold is outside tolerance")
        leader_travel = self.sign * signed_delta48(reference.position,self.leader.position)
        lag = leader_travel - signed_delta48(actual.position,self.follower.position)
        if abs(lag) > MAX_ERROR:
            raise ValueError("Follower lag exceeds 45°")
        if self.pending is not None:
            progress = signed_delta48(actual.position,self.pending.start)
            expected = nominal_encoder_delta(self.pending.pulses,*self.geometry)
            settled = (follower["data"][25] == 0 and progress*expected > 0 and
                       abs(progress-expected) <= min(DEADBAND,abs(expected)//2) and small_following_error(follower))
            if settled:
                if self.settled_since is None:self.settled_since=actual.stamp
                if actual.stamp-self.settled_since>=SETTLE_DWELL:self.pending=None
            else:self.settled_since=None
            if self.pending is not None:
                if now >= self.move_deadline:raise ValueError("Follower did not settle after its last correction")
                return None
        if abs(lag) <= DEADBAND:
            return None
        pulses = absolute_pulses(lag,*self.geometry)
        pulses = max(-self.max_pulses,min(self.max_pulses,pulses))
        if pulses:
            return Correction(pulses,actual.position,min(reference.stamp,actual.stamp)+MAX_SAMPLE_AGE)
        return None

    def dispatched(self, correction, now):
        self.pending = correction
        self.move_deadline = now + SETTLE_TIMEOUT
        self.settled_since = None

    def send(self, client, correction, profile, stop):
        class Admission:
            def is_set(self):
                return stop.is_set() or time.monotonic() >= correction.expires

        angle = absolute_segment(correction.pulses,*self.geometry)
        count = client.start_increment(angle,1,profile,Admission(),expected_geometry=self.geometry,
                                       absolute=True,expected_direction=self.direction)
        if count != abs(correction.pulses):
            raise IOError("Follower pulse count differs from planned correction")
