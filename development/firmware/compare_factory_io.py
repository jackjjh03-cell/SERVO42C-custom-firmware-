"""Compare factory and candidate hardware interfaces in the Thumb model."""
import argparse
from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory


STOCK_PREFIX_SHA256 = "6538f476ee297aac4bc265b53e21392f6fd56ccb4f52339f2f112aaebfb22e56"
APPLICATION_LIMIT = 0x7A00
SPI_SELECT = 0x40000804
SPI_STATUS = 0x40000808
SPI_DATA = 0x4000080C
TX_READY, RX_READY = 4, 2
HANDSHAKES = (TX_READY, RX_READY)*4
UART_STATUS = 0x40000010
UART_DATA = 0x40000000
PWM_GATES = (0x40000c30, 0x40000d30)
PWM_COMPARES = (0x40000c3c, 0x40000c40, 0x40000d3c, 0x40000d40)
STOCK_ENCODER, STOCK_UART_IRQ = 0x51dc, 0x2a38
STOCK_BOARD_INIT, STOCK_ENABLE = 0x2608, 0x3e80


def compare_spi(model, original, candidate, encoder_entry, raw_sample, put):
    class SpiBoard(model):
        def __init__(self, image, angle, delays, initial_mask, legacy=False):
            flash, instructions = image
            super().__init__(flash, instructions, bytearray(8192), {}, legacy=legacy)
            self.trace = []
            self.primask = initial_mask
            self.phase = 0
            self.remaining = list(delays)
            self.data = iter((0x5a, angle >> 6, 0xa5, ((angle & 63) << 2) | (angle & 3)))
            self.legacy = legacy

        def read(self, address, width):
            if address == SPI_STATUS:
                mask = HANDSHAKES[self.phase]
                if self.remaining[self.phase]:
                    self.remaining[self.phase] -= 1
                    value = TX_READY ^ RX_READY ^ mask
                else:
                    self.phase += 1
                    value = mask
            elif address == SPI_DATA:
                value = next(self.data)
            else:
                return super().read(address, width)
            self.observe("read", address, width, value)
            return value

        def write(self, address, width, value):
            if address in (SPI_SELECT, SPI_DATA):
                self.observe("write", address, width, value)
            return super().write(address, width, value)

        def observe(self, operation, address, width, value):
            assert self.legacy or self.primask == 1, (operation, address)
            self.trace.append((operation, address, width, value))

        def step(self, address):
            instruction = self.ins.get(address)
            if instruction is not None and instruction[1] in ("dsb", "isb", "dmb"):
                return address+instruction[0]
            return super().step(address)

    def pair(angle, delays, incoming_mask):
        stock = SpiBoard(original, angle, delays, incoming_mask, legacy=True)
        custom = SpiBoard(candidate, angle, delays, incoming_mask)
        stock.execute(STOCK_ENCODER)
        custom.execute(encoder_entry)
        assert stock.r[0] == custom.r[0] == angle, (angle, stock.r[0], custom.r[0])
        assert stock.trace == custom.trace, (angle, delays, stock.trace, custom.trace)
        assert stock.mmio[SPI_SELECT] == custom.mmio[SPI_SELECT] == 1
        assert stock.phase == custom.phase == len(HANDSHAKES)
        assert custom.primask == incoming_mask
        assert custom.read(raw_sample, 2) == angle+1

    for angle in range(16384):
        delays = tuple((angle >> phase) & 1 for phase in range(len(HANDSHAKES)))
        pair(angle, delays, angle & 1)
    for phase in range(len(HANDSHAKES)):
        delays = [0]*len(HANDSHAKES)
        delays[phase] = 400
        pair(0x3fff, delays, phase & 1)
    print("PASS: all 16,384 valid encoder angles matched stock on the return value and ordered SPI trace.")
    print("PASS: all eight handshakes matched stock when ready on the 401st poll.")

    failures = 0
    for phase in range(len(HANDSHAKES)):
        delays = [0]*len(HANDSHAKES)
        delays[phase] = 401
        stock = SpiBoard(original, 1234, delays, 0, legacy=True)
        stock.execute(STOCK_ENCODER)
        assert stock.r[0] == 0 and stock.mmio[SPI_SELECT] == 0
        for mode in (0, 1, 2):
            for initial_mask in (0, 1):
                custom = SpiBoard(candidate, 1234, delays, initial_mask)
                custom.ram[0x735] = mode
                custom.ram[0x5e2] = 1
                put(custom.ram, raw_sample-0x20000000, 1235, 2)
                custom.mmio.update(dict.fromkeys(PWM_GATES, 0x1000))
                custom.mmio.update(dict.fromkeys(PWM_COMPARES, 1199))
                custom.execute(encoder_entry)
                assert custom.trace[:-1] == stock.trace
                assert custom.trace[-1] == ("write", SPI_SELECT, 4, 1)
                assert custom.primask == initial_mask and custom.r[0] == 0
                assert custom.read(raw_sample, 2) == 0
                if mode:
                    assert custom.ram[0x620] == 4 and custom.ram[0x5e2] == 0
                    assert not any(custom.mmio[gate] & 0x1000 for gate in PWM_GATES)
                    assert all(custom.mmio[reg] & 0xffff == 1200 for reg in PWM_COMPARES)
                else:
                    assert custom.ram[0x620] == 0 and custom.ram[0x5e2] == 1
                    assert all(custom.mmio[gate] & 0x1000 for gate in PWM_GATES)
                failures += 1
    print("PASS: {} candidate timeout cases restored the incoming interrupt mask and deasserted SPI.".format(failures))
    print("      FOC/UART cleared drive gates and neutralized PWM. OPEN retained its encoder independence.")


def make_packet(body):
    return body+bytes((sum(body) & 255,))


def exchange(board, entry, request):
    for value in request:
        board.mmio.update({UART_STATUS: 1, UART_DATA: value})
        board.execute(entry)
    assert 0 < board.ram[0x6aa] <= 7, request.hex()
    reply = bytearray((board.mmio[UART_DATA] & 255,))
    while board.ram[0x6aa]:
        board.mmio[UART_STATUS] = 2
        board.execute(entry)
        reply.append(board.mmio[UART_DATA] & 255)
    board.mmio[UART_STATUS] = 2
    board.execute(entry)
    return bytes(reply)


def compare_uart(model, stock, candidate, candidate_irq, put):
    checked = 0
    for address in range(0xe0, 0xea):
        for mode in (0, 1, 2):
            for value in (0, 1, 127, 128, 255, 256, 32768, 65535, 1 << 31, (1 << 48)-1):
                ram = bytearray(8192)
                fields = (
                    (0x740, address, 2), (0x735, mode, 1),
                    (0x638, value, 4), (0x63c, value >> 32, 4),
                    (0x680, value, 4), (0x664, address, 4),
                    (0x690, -value, 4), (0x668, mode, 4),
                    (0x66c, value, 2), (0x5e2, value & 1, 1), (0x649, (value >> 1) & 1, 1),
                )
                for offset, field, size in fields:
                    put(ram, offset, field, size)
                payloads = {
                    0x30: value.to_bytes(6, "big") if mode else b"\0",
                    0x33: ((value-address) & 0xffffffff).to_bytes(4, "big"),
                    0x36: ((-value-mode) & 0xffffffff).to_bytes(4, "big"),
                    0x39: (value & 0xffff).to_bytes(2, "big"),
                    0x3a: bytes((1 if value & 1 else 2,)),
                    0x3e: bytes((1 if value & 2 else 2,)),
                }
                for op, payload in payloads.items():
                    expected = make_packet(bytes((address,))+payload)
                    request = make_packet(bytes((address, op)))
                    mmio = {0x40020d00: 0x4000, 0x40020c38: 0, 0x40000004: 1, 0x40000014: 3}
                    original = model(*stock, ram, mmio, legacy=True)
                    custom = model(*candidate, ram, mmio)
                    recorded = exchange(original, STOCK_UART_IRQ, request)
                    result = exchange(custom, candidate_irq, request)
                    assert recorded == result == expected, (address, mode, value, op, recorded, result, expected)
                    # The parser owns 0x6a8--0x6bb. Read commands must
                    # leave the runtime configuration and control state intact.
                    for board in (original, custom):
                        assert board.ram[:0x6a8] == ram[:0x6a8] and board.ram[0x6bc:0xa54] == ram[0x6bc:0xa54]
                    checked += 1
    print("PASS: {} native read-only UART responses matched stock and the independent wire-format oracle.".format(checked))
    print("      All ten addresses, all three modes and signed and wrapped field values were covered.")


def compare_board_init(board_model, pin_effects, stock, candidate, symbols):
    # The pinned board-init regression records GPIO assignments separately
    # from register writes. The optimized build inlines several subroutines.
    # Compare complete port/register traces without those private call points.
    scatter_end = int.from_bytes(stock[0][0x334:0x338], "little")
    rng = Random(0x42c813)
    seen_registers = set()
    writes = 0
    for clock in (4000000, 8000000, 16000000, 24000000, 32000000, 48000000):
        for trial in range(12):
            memory = bytes(8192) if trial == 0 else rng.getrandbits(8192*8).to_bytes(8192, "little")
            mmio = {reg: rng.getrandbits(32) for reg in sorted(seen_registers)} if trial >= 2 else {}
            mmio[0x40020d04] = mmio.get(0x40020d04, 0) | (1 << 9)
            registers = [rng.getrandbits(32) for _ in range(13)]
            registers[4] = scatter_end
            results = []
            for legacy in (True, False):
                events = []

                def frequency(board):
                    events.append(("clock", clock))
                    board.r[0] = clock

                def delay(board):
                    events.append(("delay_ms", board.r[0]))

                freq = 0x1924 if legacy else symbols["peripheral_clock_frequency"] & ~1
                wait = 0x2de8 if legacy else symbols["factory_delay_ms"] & ~1
                gpio = 0x137c if legacy else symbols["gpio_config_pin"] & ~1
                board = board_model(*(stock if legacy else candidate), memory, mmio, legacy=legacy,
                                    points={gpio: "gpio_config_pin"},
                                    callbacks={freq: ("clock", frequency), wait: ("delay", delay)})
                if not legacy:
                    board.stack_floor = symbols["__stack_floor"]
                board.r[:13] = registers
                board.execute(STOCK_BOARD_INIT if legacy else symbols["factory_board_init"] & ~1)
                results.append((board, events))
            (original, original_events), (custom, custom_events) = results
            assert original.trace == custom.trace, (clock, trial, original.trace, custom.trace)
            assert original.mmio == custom.mmio and original.ram[:0xa54] == custom.ram[:0xa54]
            assert original_events == custom_events and pin_effects(original.pins) == pin_effects(custom.pins)
            seen_registers.update(original.mmio)
            writes += len(original.trace)
    print("PASS: 72 board-initialization cases and {:,} ordered peripheral and NVIC writes matched stock.".format(writes))
    print("      GPIO effects, final modeled RAM/registers, and requested clock and delays matched.")


def compare_enable(model, stock, candidate, symbols, put):
    checked = 0
    for mode in (0, 1, 2):
        for policy in (0, 1, 2):
            for pin_high in (0, 1):
                for uart_requested in (0, 1):
                    ram = bytearray(8192)
                    ram[0x735], ram[0x734], ram[0x607], ram[0xb] = mode, policy, uart_requested, 1
                    put(ram, 0x8dc, 0x00010001, 4)
                    mmio = {0x40020d44: pin_high << 7}
                    physical = int(policy == 2 or pin_high == policy)
                    original = model(*stock, ram, mmio, legacy=True)
                    custom = model(*candidate, ram, mmio)
                    original.execute(STOCK_ENABLE)
                    custom.execute(symbols["read_enable_state"] & ~1)
                    expected_stock = uart_requested if mode == 2 else physical
                    expected_candidate = (uart_requested & physical) if mode == 2 else physical
                    assert original.r[0] == expected_stock and custom.r[0] == expected_candidate
                    assert original.mmio == custom.mmio == mmio
                    custom.ram[symbols["studio_inhibit"]-0x20000000] = 1
                    custom.execute(symbols["read_enable_state"] & ~1)
                    assert custom.r[0] == 0
                    checked += 1
    print("PASS: {} enable-policy combinations covered L, H, Hold, both EN levels and UART request state.".format(checked))
    print("      OPEN/FOC matched stock. UART also honored physical EN, and software inhibit took precedence in all modes.")


def compare_calibration(model, stock, candidate, symbols, put):
    checked = 0
    for start, direction in ((0, 1), (16256, 1), (0, -1), (101, -1)):
        knots = [(start+direction*(i*16384//200)) & 0x3fff for i in range(200)]
        memory = bytearray(8192)
        for index, knot in enumerate(knots):
            put(memory, 0x748+2*index, knot, 2)
        put(memory, 0x8d8, max(knots), 2)
        put(memory, 0x8da, min(knots), 2)
        samples = sorted({(knot+distance) & 0x3fff for knot in knots for distance in (-1, 0, 1, direction*40)})
        original = model(*stock, memory, {}, legacy=True)
        custom = model(*candidate, memory, {})
        for raw in samples:
            original.r[0] = custom.r[0] = raw
            original.execute(0x26e8)
            custom.execute(symbols["encoder_inverse_lookup"] & ~1)
            assert original.r[0] & 0xffff == custom.r[0] & 0xffff, (start, direction, raw, original.r[0], custom.r[0])
            checked += 1
    print("PASS: {:,} calibration interpolation samples matched the stock LUT halfwords.".format(checked))
    print("      Tested both winding directions, wrap near zero, knots, adjacent counts and interior samples.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Generated pinned R02 source directory")
    parser.add_argument("candidate", type=Path, help="Linked candidate ELF")
    parser.add_argument("stock_prefix", type=Path, help="Public reassembled stock prefix")
    args = parser.parse_args()
    prefix = args.stock_prefix.read_bytes()
    if len(prefix) != 0x7a44 or sha256(prefix).hexdigest() != STOCK_PREFIX_SHA256:
        parser.error("Stock prefix does not match the exact reconstructed reference")
    sys.path.insert(0, str(args.source/"tools"))
    from audit_factory import nm, wrap_original
    from board_init_compare import BoardVM, pin_effects
    from inspect_elf import read_application
    from integration import VM, put
    from thumb_model import load_ins

    symbols = nm(args.candidate)
    candidate_flash = read_application(args.candidate)[0].ljust(65536, b"\xff")
    candidate = (candidate_flash, load_ins(args.candidate, 0xc0, symbols["__flash_code_end"]))
    stock_flash = prefix.ljust(65536, b"\xff")
    with TemporaryDirectory() as temporary:
        stock_elf = wrap_original(stock_flash, Path(temporary))
        stock = (stock_flash, load_ins(stock_elf, 0xc0, APPLICATION_LIMIT))

        class CandidateStack(VM):
            stack_floor = symbols["__stack_floor"]

        compare_spi(CandidateStack, stock, candidate, symbols["factory_read_encoder"] & ~1,
                    symbols["studio_raw_encoder_sample"], put)
        compare_uart(CandidateStack, stock, candidate, symbols["uart0_irq"] & ~1, put)
        compare_board_init(BoardVM, pin_effects, stock, candidate, symbols)
        compare_enable(CandidateStack, stock, candidate, symbols, put)
        compare_calibration(CandidateStack, stock, candidate, symbols, put)
    print("Each test executed ARM instructions with modeled registers. Physical timing and motor behavior were outside this model.")


if __name__ == "__main__":
    main()
