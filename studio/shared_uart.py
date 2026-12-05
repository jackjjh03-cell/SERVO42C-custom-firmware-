"""One native UART host on a full-duplex bus with an isolated return path."""

from collections import deque
from contextlib import contextmanager, nullcontext
import errno
from threading import Condition
from time import monotonic


STOP, LEASE, NORMAL = range(3)
READ_TIMEOUT = .15
WRITE_TIMEOUT = .10
TURNAROUND = .003
RECOVERY_GAP = .22             # allow TIM2 to expire a partial native frame
EXCLUSIVE_MESSAGE = "Disconnect the other controller windows on this adapter before this operation."


def handle_failed(error):
    if error.errno in (errno.EBADF, errno.EIO, errno.ENODEV, errno.ENXIO):
        return True
    try:
        from serial import SerialException
    except ImportError:
        return False
    return isinstance(error, SerialException)


class SharedUARTBusy(ValueError):
    """The bus refused an operation before transmitting its request."""


class SharedUART:
    def __init__(self, device, baud, open_port):
        self.device = device
        self.baud = baud
        self.open_port = open_port
        self.condition = Condition()
        self.claims = {}
        self.connected = set()
        self.maintenance = None
        self.waiters = tuple(deque() for _ in range(3))
        self.active = False
        self.port = None
        self.generation = 0
        self.next_request = 0.0

    def reserve(self, owner, address):
        with self.condition:
            if self.maintenance is not None:
                raise SharedUARTBusy("Wait for the settings or calibration operation on this adapter to finish.")
            if address in self.claims:
                other = self.claims[address].owner
                raise SharedUARTBusy("Address {:02X} on {} is open in Controller {}. Choose a different address.".format(
                    address, self.device, other.controller_number))
            endpoint = SharedEndpoint(self, owner, address)
            self.claims[address] = endpoint
            return endpoint

    def release(self, endpoint):
        with self.condition:
            if self.claims.get(endpoint.address) is endpoint:
                del self.claims[endpoint.address]
            return not self.claims

    @contextmanager
    def access(self, priority, wait_for_idle=False):
        ticket = object()
        with self.condition:
            queue = self.waiters[priority]
            queue.append(ticket)
            while True:
                first = not self.active and not any(self.waiters[:priority]) and queue[0] is ticket
                delay = self.next_request - monotonic() if wait_for_idle else 0
                if first and delay <= 0:
                    break
                self.condition.wait(delay if first else None)
            queue.popleft()
            self.active = True
        try:
            yield
        finally:
            with self.condition:
                self.active = False
                self.condition.notify_all()

    def drop_handle(self):
        port, self.port = self.port, None
        self.generation += 1
        if port is not None:
            port.close()


class SharedEndpoint:
    def __init__(self, bus, owner, address):
        self.bus = bus
        self.owner = owner
        self.address = address
        self.baudrate = bus.baud
        self.generation = None

    def connect(self):
        bus = self.bus
        with bus.access(NORMAL):
            if bus.port is None:
                bus.port = bus.open_port(bus.device, bus.baud, READ_TIMEOUT, WRITE_TIMEOUT)
            bus.connected.add(self)
            self.generation = bus.generation

    def close(self):
        bus = self.bus
        with bus.access(NORMAL):
            self.generation = None
            bus.connected.discard(self)
            if not bus.connected and bus.port is not None:
                bus.drop_handle()

    def check_exclusive(self):
        with self.bus.condition:
            if len(self.bus.claims) != 1:
                raise SharedUARTBusy(EXCLUSIVE_MESSAGE)

    @contextmanager
    def exclusive(self):
        bus = self.bus
        with bus.condition:
            self.check_exclusive()
            previous = bus.maintenance
            bus.maintenance = self
        try:
            yield
        finally:
            with bus.condition:
                bus.maintenance = previous

    @contextmanager
    def transaction(self, priority, slow):
        bus = self.bus
        with self.exclusive() if slow else nullcontext(), bus.access(priority, wait_for_idle=True):
            if self.generation is None or self.generation != bus.generation or bus.port is None:
                raise IOError("Shared adapter connection was lost. Reconnect this controller before trying again.")
            gap = TURNAROUND
            try:
                yield bus.port
            except OSError as exc:
                gap = RECOVERY_GAP
                # A failed USB handle invalidates every attached client.
                # Only an explicit connection or read-only discovery can open another.
                if handle_failed(exc):
                    try:
                        bus.drop_handle()
                    except OSError:
                        pass
                raise
            finally:
                bus.next_request = monotonic() + gap
