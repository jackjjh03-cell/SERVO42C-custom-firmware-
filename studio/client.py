"""Synchronous serial client; call from a single Studio worker, not the UI thread.
Python 3.8-compatible. No command is retried automatically.
"""
import struct
import time
from . import protocol as p


class LinkError(Exception):
    """Transport failed; the outcome of a sent write may be unknown."""


class ReplyTimeout(LinkError):
    """No matching reply received; only read-only requests may be retried."""


class DeviceRejected(Exception):
    def __init__(self, opcode, status):
        self.opcode, self.status = opcode, status
        reason = {1: "invalid command length", 2: "not permitted in the current state or invalid parameters", 3: "unsupported by this firmware or state"}.get(status, "unknown device error")
        super().__init__("Command {} rejected: {} (status {})".format(opcode, reason, status))


class FrameReader:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        packets = []
        while True:
            start = self.buffer.find(p.SYNC)
            if start < 0:
                self.buffer[:] = self.buffer[-1:] if self.buffer[-1:] == p.SYNC[:1] else b""
                return packets
            del self.buffer[:start]
            if len(self.buffer) < 6:
                return packets
            size = self.buffer[5]
            if self.buffer[2] != p.VERSION or size > p.MAX_PAYLOAD:
                del self.buffer[0]
                continue
            end = 8 + size
            if len(self.buffer) < end:
                return packets
            candidate = bytes(self.buffer[:end])
            try:
                packets.append(p.decode(candidate))
            except ValueError:
                del self.buffer[0]
                continue
            del self.buffer[:end]


READ_FORMATS = {
    p.HELLO: struct.Struct("<4B"), p.STATUS: p.STATUS_DATA,
    p.GET_CONFIG: p.CONFIG, p.GET_PID: p.PID_CONFIG,
    p.GET_MOTION: p.MOTION_CONFIG, p.GET_CONTROL: p.CONTROL_DATA,
    p.GET_BENCH: p.BENCH_DATA, p.GET_RUN: p.RUN_DATA,
    p.GET_LIMITS: p.LIMITS_DATA, p.GET_LIVE_PID: p.LIVE_PID_DATA,
    p.GET_STORAGE: p.STORAGE_DATA, p.GET_DRIVE: p.DRIVE_DATA,
    p.GET_TIMING: p.TIMING_DATA, p.GET_RATE: p.RATE_DATA,
    p.GET_TORQUE: p.TORQUE_DATA, p.GET_CALIBRATION: p.CALIBRATION_DATA,
    p.TRACE_STATUS: p.TRACE_STATUS_DATA, p.CAL_STATUS: p.CAL_STATUS_DATA, p.LUT_STATUS: p.LUT_STATUS_DATA,
    p.CAL_READINESS: p.CAL_READINESS_DATA, p.GET_ACQUISITION: p.ACQUISITION_DATA,
    p.GET_FAILURE: p.FAILURE_DATA, p.GET_ELECTRICAL_FAILURE: p.ELECTRICAL_FAILURE_DATA,
    p.GET_ADC_STATS: p.ADC_STATS_DATA, p.GET_INHIBIT_REGS: p.INHIBIT_REGS_DATA,
    p.GET_BENCH_EVENT: p.BENCH_EVENT_DATA, p.GET_FAST_BENCH: p.FAST_BENCH_DATA, p.GET_FLASH_FAILURE: p.FLASH_FAILURE_DATA,
    p.ADC_HISTORY: p.ADC_HISTORY_DATA, p.ADC_CAPTURE_REGS0: p.ADC_CAPTURE_REGS_DATA, p.ADC_CAPTURE_REGS1: p.ADC_CAPTURE_REGS_DATA,
}
WRITE_FORMATS = {
    p.SET_CONFIG: p.CONFIG, p.SET_PID: p.PID_CONFIG,
    p.SET_MOTION: p.MOTION_CONFIG, p.SET_LIMITS: p.LIMITS_DATA,
    p.SET_LIVE_PID: p.PID_CONFIG, p.SET_DRIVE: p.DRIVE_DATA,
    p.SET_ENABLE_HOLD: p.MODE_DATA,
    p.SELECT_MODE: p.MODE_DATA, p.MOVE_ABS: p.POSITION_DATA,
    p.CONFIRM_REFERENCE: p.POSITION_DATA, p.TEACH_APPLY: p.TEACH_MARGIN_DATA,
    p.SET_RATE: p.RATE_COMMAND, p.SET_TORQUE: p.TORQUE_COMMAND, p.TRACE_START: p.TRACE_START_DATA, p.CAL_START: p.CAL_START_DATA, p.LUT_BEGIN: p.LUT_BEGIN_DATA, p.LUT_WRITE: p.LUT_WRITE_DATA,
}
NO_PAYLOAD = {p.DISABLE, p.ACK, p.ARM, p.TEACH_BEGIN, p.TEACH_CANCEL, p.SAVE_SETTINGS, p.TRACE_STOP, p.CAL_STEP, p.CAL_STOP, p.LUT_FINISH, p.LUT_ABORT}
STATUS_FIELDS = ("state", "mode", "faults", "observed", "warnings", "target", "actual",
                 "speed_counts_s", "load_permille", "position_lost")
RUN_FIELDS = ("flags", "pending_fault", "tick", "adc_count", "missed_ticks")
MODE_NAMES = ("Closed-loop Step/Dir", "Position", "Velocity", "Jog", "Torque", "Open-loop Step/Dir")


class ControllerClient:
    def __init__(self, port, timeout=0.5, clock=time.monotonic):
        self.port = port
        self.timeout = timeout
        self.clock = clock
        self.sequence = 0
        self.reader = FrameReader()
        self.read_retries=0
        self.transactions=0
        self.last_request=None
        self.last_reply=None
        self.traffic=None
        self.traffic_source='system'
        if timeout <= 0:
            raise ValueError("timeout must be positive")

    @classmethod
    def open(cls, device, baud=115200, timeout=0.5):
        import serial  # optional until physical connection is requested
        port = serial.Serial(port=None, baudrate=baud, timeout=0.02, write_timeout=timeout)
        port.dtr = False
        port.rts = False
        port.port = device
        try:
            port.open()
            port.reset_input_buffer()
        except Exception:
            port.close()
            raise
        return cls(port, timeout)

    def close(self):
        self.port.close()

    def log(self,kind,opcode=0,sequence=-1,data=b"",note="",error=False):
        if self.traffic is not None:
            self.traffic.record(self.traffic_source,kind,opcode,sequence,data,note,error)

    def request(self, opcode, payload=b"", timeout=None):
        if not 0 < opcode < 128:
            raise ValueError("invalid request opcode")
        duration = self.timeout if timeout is None else timeout
        if duration <= 0:
            raise ValueError("timeout must be positive")
        seq = self.sequence
        self.sequence = (seq + 1) & 255
        packet = p.frame(seq, opcode, payload)
        # Allow the final TC IRQ to return the pin to receive mode.
        if self.transactions:time.sleep(0.003)
        self.transactions+=1
        self.last_request=opcode
        # A partial old frame must not consume the next transaction's response.
        self.reader.buffer.clear()
        self.log("TX",opcode,seq,packet,"write attempt")
        try:
            if self.port.write(packet) != len(packet):
                raise LinkError("partial serial write; command outcome unknown")
            deadline = self.clock() + duration
            while self.clock() < deadline:
                chunk=self.port.read(64)
                if chunk:self.log("BYTES",opcode,seq,chunk,"raw received bytes")
                for rx_seq, rx_op, data in self.reader.feed(chunk):
                    matched=rx_seq==seq and rx_op==(opcode|0x80)
                    self.log("RX",rx_op,rx_seq,p.frame(rx_seq,rx_op,data),"matched" if matched else "ignored: stale or adapter echo",matched and (not data or bool(data[0])))
                    if not matched:
                        continue  # stale reply or adapter echo
                    if not data:
                        raise LinkError("missing response status")
                    self.last_reply=opcode
                    if data[0]:
                        raise DeviceRejected(opcode, data[0])
                    return data[1:]
        except (LinkError, DeviceRejected) as exc:
            self.log("ERROR",opcode,seq,note=str(exc),error=True)
            raise
        except Exception as exc:
            self.log("ERROR",opcode,seq,note="serial I/O failed: "+str(exc),error=True)
            raise LinkError("serial I/O failed; command outcome unknown") from exc
        self.log("ERROR",opcode,seq,note="reply timeout",error=True)
        raise ReplyTimeout("reply timeout for command {}".format(opcode))

    def read(self, opcode):
        fmt = READ_FORMATS[opcode]
        try:data = self.request(opcode)
        except ReplyTimeout:
            # Retry only read-only requests, once, with a new sequence.
            self.read_retries+=1
            self.log("EVENT",opcode,note="read-only timeout retry (once)")
            time.sleep(0.025)
            data = self.request(opcode)
        if len(data) != fmt.size:
            raise LinkError("unexpected reply size for command {}".format(opcode))
        return fmt.unpack(data)

    def write(self, opcode, *values):
        if opcode in NO_PAYLOAD and not values:
            payload = b""
        else:
            payload = WRITE_FORMATS[opcode].pack(*values)
        # Flash programming is slower than an ordinary command; no retries.
        result = self.request(opcode, payload, timeout=5.0 if opcode in (p.SAVE_SETTINGS,p.LUT_BEGIN,p.LUT_WRITE,p.LUT_FINISH) else None)
        if result:
            raise LinkError("unexpected write reply")

    def status(self):
        return dict(zip(STATUS_FIELDS, self.read(p.STATUS)))

    def run_status(self):
        return dict(zip(RUN_FIELDS, self.read(p.GET_RUN)))

    def capture_limit(self, maximum):
        data = self.request(p.TEACH_CAPTURE, bytes((int(bool(maximum)),)))
        if len(data) != p.POSITION_DATA.size:
            raise LinkError("invalid capture reply")
        return p.POSITION_DATA.unpack(data)[0]

    def read_trace(self):
        count, requested, interval, flags = self.read(p.TRACE_STATUS)
        if flags & 1 or count > requested or requested > 160:
            raise LinkError("Trace is running or invalid")
        rows = []
        for offset in range(0, count, 2):
            size = min(2, count-offset)
            header = p.TRACE_READ_DATA.pack(offset,size)
            data = self.request(p.TRACE_READ,header)
            if len(data) != len(header)+size*p.TRACE_SAMPLE.size or data[:len(header)] != header:
                raise LinkError("Trace reply mismatch")
            rows.extend(p.TRACE_SAMPLE.iter_unpack(data[len(header):]))
        return rows, interval, bool(flags & 2)
