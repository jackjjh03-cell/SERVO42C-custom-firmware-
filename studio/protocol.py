"""Wire contract for OpenSERVO42C prototype. Python 3.8+, no GUI or serial I/O."""
import struct
SYNC = b"\xa5\x5a"
VERSION = 1
MAX_PAYLOAD = 48
CAP_DIAGNOSTIC_ONLY = 1
HELLO, STATUS, GET_CONFIG, SET_CONFIG, DISABLE, ACK = range(1, 7)
GET_PID, SET_PID, GET_MOTION, SET_MOTION, GET_CONTROL = range(7, 12)
CONFIG = struct.Struct("<IIIHHHB")
STATUS_DATA = struct.Struct("<BBIIIiiiHB")
PID_CONFIG = struct.Struct("<IIIIH")
MOTION_CONFIG = struct.Struct("<IIIIB")
CONTROL_DATA = struct.Struct("<iIIB")
GET_BENCH = 12
BENCH_DATA = struct.Struct("<7I8H3B")
BENCH_FIELDS = ("ms", "core_hz", "adc_samples", "adc_errors", "encoder_errors",
                "missed_ticks", "uart_dropped", "scale", "slot1", "slot2",
                "raw_angle", "cal_angle", "pulse", "offset1", "offset2",
                "board_status", "encoder_status", "flags")

def bench_snapshot(payload):
    return dict(zip(BENCH_FIELDS, BENCH_DATA.unpack(payload)))

def crc16(data):
    crc = 0xffff
    for value in data:
        crc ^= value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1021 if crc & 0x8000 else 0)) & 0xffff
    return crc

def frame(sequence, opcode, payload=b""):
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too long")
    body = bytes((VERSION, sequence, opcode, len(payload))) + payload
    return SYNC + body + struct.pack("<H", crc16(body))

def decode(packet):
    if len(packet) < 8 or packet[:2] != SYNC or packet[2] != VERSION:
        raise ValueError("invalid header")
    size = packet[5]
    if size > MAX_PAYLOAD or len(packet) != 8 + size:
        raise ValueError("invalid length")
    if crc16(packet[2:-2]) != struct.unpack("<H", packet[-2:])[0]:
        raise ValueError("invalid CRC")
    return packet[3], packet[4], packet[6:-2]

def response(packet, sequence, opcode):
    seq, op, payload = decode(packet)
    if seq != sequence or op != opcode | 0x80 or not payload:
        raise ValueError("unexpected reply")
    if payload[0] != 0:
        raise ValueError("controller rejected request: {}".format(payload[0]))
    return payload[1:]

ARM, SELECT_MODE, MOVE_ABS, GET_RUN = range(13, 17)
RUN_DATA = struct.Struct("<BBIII")
MODE_DATA = struct.Struct("<B")
POSITION_DATA = struct.Struct("<i")
GET_LIMITS, SET_LIMITS, CONFIRM_REFERENCE, SET_LIVE_PID, GET_LIVE_PID = range(17, 22)
LIMITS_DATA = struct.Struct("<iiB")
LIVE_PID_DATA = struct.Struct("<BIIIIH")

TEACH_BEGIN, TEACH_CAPTURE, TEACH_APPLY, TEACH_CANCEL = range(22, 26)
TEACH_MARGIN_DATA = struct.Struct("<II")
RUN_TEACHING = 16
RUN_REFERENCE_VALID = 32

GET_STORAGE, SAVE_SETTINGS = range(26, 28)
STORAGE_DATA = struct.Struct("<BBI")

GET_DRIVE, SET_DRIVE = range(28, 30)
DRIVE_DATA = struct.Struct("<5HBBHB")

GET_TIMING = 30
TIMING_DATA = struct.Struct("<6I") # peak core clocks, observed overruns, per loop

SET_RATE, GET_RATE = range(31, 33)
RATE_COMMAND = struct.Struct("<iH") # counts/s, jog lease in ms (zero for velocity)
RATE_DATA = struct.Struct("<iiH") # requested counts/s, ramped milli-counts/s, remaining lease

SET_TORQUE, GET_TORQUE = range(33, 35)
TORQUE_COMMAND = struct.Struct("<iH") # signed raw ADC current counts, lease ms
TORQUE_DATA = struct.Struct("<iiHB") # requested, applied demand, lease, cutoff flags
TORQUE_TIMEOUT, TORQUE_SPEED, TORQUE_LIMIT = 1, 2, 4

GET_CALIBRATION = 35
CALIBRATION_DATA = struct.Struct("<i4HB") # winding, maximum jump, forward, reverse, flat, flags

TRACE_START, TRACE_STOP, TRACE_STATUS, TRACE_READ = range(36, 40)
TRACE_START_DATA = struct.Struct("<HH")
TRACE_STATUS_DATA = struct.Struct("<HHHB")
TRACE_READ_DATA = struct.Struct("<HB")
TRACE_SAMPLE = struct.Struct("<IiihH")

CAL_START, CAL_STEP, CAL_STATUS, CAL_STOP = range(40, 44)
CAL_START_DATA = struct.Struct("<H")
CAL_STATUS_DATA = struct.Struct("<HHB") # index, settled raw angle, flags
CAL_ACTIVE, CAL_READY, CAL_DONE, CAL_ABORTED = 1, 2, 4, 8

LUT_BEGIN, LUT_WRITE, LUT_FINISH, LUT_STATUS, LUT_ABORT = range(44, 49)
LUT_BEGIN_DATA = struct.Struct("<I")
LUT_WRITE_DATA = struct.Struct("<H32s")
LUT_STATUS_DATA = struct.Struct("<HBB")
LUT_LEGACY, LUT_DIRTY, LUT_VERIFIED = 0, 1, 2
CAL_READINESS = 49
CAL_READINESS_DATA = struct.Struct('<HH') # blocker bitmask, phase current limit
SET_ENABLE_HOLD = 51
RUN_SOFTWARE_HOLD = 64
RUN_HOLD_SUPPORTED = 128
GET_ELECTRICAL_FAILURE = 53
ELECTRICAL_FAILURE_DATA = struct.Struct('<8I')
GET_FAILURE = 52
FAILURE_DATA = struct.Struct('<11I')
GET_ACQUISITION = 50
ACQUISITION_DATA = struct.Struct('<9I')

# Optional read-only diagnostic image extensions.
GET_ADC_STATS = 54
ADC_STATS_DATA = struct.Struct('<4I6H')
GET_INHIBIT_REGS = 55
INHIBIT_REGS_DATA = struct.Struct('<8I')

GET_BENCH_EVENT = 56
BENCH_EVENT_DATA = struct.Struct('<7I')

GET_FAST_BENCH = 57
FAST_BENCH_DATA = struct.Struct('<9I') # passive full-rate startup timing, no PWM writes

GET_FLASH_FAILURE = 58
FLASH_FAILURE_DATA = struct.Struct('<7I')

# Inhibited BRINGUP 0.1.31+: frozen ADC incident history and register pages.
ADC_HISTORY, ADC_HISTORY_READ, ADC_CAPTURE_REGS0, ADC_CAPTURE_REGS1 = range(59,63)
ADC_HISTORY_DATA = struct.Struct('<3I')
ADC_HISTORY_ROW = struct.Struct('<11I')
ADC_CAPTURE_REGS_DATA = struct.Struct('<11I')
