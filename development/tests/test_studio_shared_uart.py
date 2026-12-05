"""Exercise native packets and multiple clients over one modeled serial handle."""

from concurrent.futures import ThreadPoolExecutor
from errno import EIO
from threading import Event, Thread
import os
import time
from types import SimpleNamespace
import unittest

from studio.controller_dashboard import close_controller, open_serial_port, open_shared_controller, read_snapshot
from studio.core.factory_motion import MotionCancelled
from studio.core.factory_studio import (
    FactoryClient, SHARED_UART_SELECTOR, SHARED_UART_SIGNATURE, SharedUARTFirmwareError,
    motion_exchange, packet,
)
from studio.shared_uart import RECOVERY_GAP, SharedUART, SharedUARTBusy, LEASE, NORMAL, STOP


class SharedWire:
    """Two controller endpoints with separate host-TX and controller-reply wiring."""
    def __init__(self):
        self.frames = []
        self.frame_times = []
        self.rx = b""
        self.timeout = .15
        self.opens = 0
        self.closes = 0
        self.fault = None
        self.silent = set()
        self.echo = False
        self.shared_firmware = {0xe0, 0xe1}
        self.motors = {
            0xe0: SimpleNamespace(mode=1, drive=0, pulse=0, count=65536, motion=0),
            0xe1: SimpleNamespace(mode=2, drive=1, pulse=0, count=3*65536, motion=0),
        }

    def open(self, device, baud, timeout, write_timeout):
        assert baud == 115200
        self.opens += 1
        return self

    def close(self):
        self.closes += 1

    def reset_input_buffer(self):
        self.rx = b""

    def read(self, count):
        result, self.rx = self.rx[:count], self.rx[count:]
        return result

    def write(self, frame):
        address, op, *args, checksum = frame
        assert checksum == sum(frame[:-1]) & 255
        self.frames.append((address, op, tuple(args)))
        self.frame_times.append(time.monotonic())
        if self.fault is not None:
            raise self.fault
        if self.echo:
            self.rx = frame
        if address in self.silent:
            return len(frame)
        motor = self.motors[address]
        if op == 0x8d:
            values = {
                0: motor.mode, 1: 115200, 2: address, 3: 16, 6: 2, 7: 1, 11: 25,
                19: 65535, 24: motor.drive, 25: motor.motion, 28: motor.pulse,
                31: motor.drive, 35: 1, 36: 1, 37: 1, 0xfe: 0x4f533432,
                0xfd: 0x00010004, 0xed: 0x52303232, 0xe7: 0x55415231,
                0xfc: 1-motor.drive, 0xfb: 1, 0xf6: 3*motor.drive,
                SHARED_UART_SELECTOR: SHARED_UART_SIGNATURE if address in self.shared_firmware else 0xffffffff,
            }
            count, value = 4, values.get(args[0], 0)
        elif op == 0x30:
            count, value = 6, motor.count
        elif op == 0x3a:
            count, value = 1, 2-motor.drive
        elif op == 0x8e and args == [0]:
            motor.drive = motor.motion = 0
            count, value = 1, 1
        elif op == 0xf7:
            motor.motion = 0
            count, value = 1, 1
        elif op == 0xfd:
            motor.motion = 2
            count, value = 1, 1
        elif op == 0xa6:
            motor.profile = args
            count, value = 1, 1
        elif op == 0xa4:
            count, value = 1, 1
        else:
            raise AssertionError("Unexpected request: {}".format(frame.hex()))
        if op == 0x8d and args == [0xf9]:
            value = int.from_bytes(bytes(getattr(motor, 'profile', [0, 0])), "big")
        self.rx += packet(address, *value.to_bytes(count, "big"))
        return len(frame)


class SharedUARTTests(unittest.TestCase):
    def setUp(self):
        self.wire = SharedWire()
        self.bus = SharedUART("COM12", 115200, self.wire.open)
        self.a = self.bus.reserve(SimpleNamespace(controller_number=1), 0xe0)
        self.b = self.bus.reserve(SimpleNamespace(controller_number=2), 0xe1)
        self.first = open_shared_controller(self.a)
        self.second = open_shared_controller(self.b)
        self.wire.frames.clear()
        self.wire.frame_times.clear()
        self.addCleanup(close_controller, self.first)
        self.addCleanup(close_controller, self.second)

    def test_shared_handle_address_isolation_and_concurrent_close(self):
        self.wire.echo = True
        self.first.echo = self.second.echo = None
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(self.first.identify)
            second = workers.submit(self.second.identify)
            self.assertEqual((first.result(3), second.result(3)), (1, 2))
            self.assertEqual(self.wire.opens, 1)
            self.assertTrue(self.first.echo and self.second.echo)
            self.assertTrue(all(op == 0x8d for _, op, _ in self.wire.frames))
            self.second.stop_disable()
            self.assertEqual([f for f in self.wire.frames if f[1] == 0x8e], [(0xe1, 0x8e, (0,))])
            first = workers.submit(close_controller, self.first)
            second = workers.submit(close_controller, self.second)
            first.result(2)
            second.result(2)
        self.assertEqual(self.wire.closes, 1)

    def test_old_firmware_is_refused_on_shared_adapter_but_identifies_on_dedicated(self):
        close_controller(self.second)
        self.wire.shared_firmware.remove(0xe1)
        for echo in (False, True):
            with self.subTest(echo=echo):
                self.wire.echo = echo
                self.wire.frames.clear()
                with self.assertRaisesRegex(SharedUARTFirmwareError, "dedicated adapter"):
                    open_shared_controller(self.b)
                self.assertEqual(self.wire.frames, [(0xe1, 0x8d, (SHARED_UART_SELECTOR,))])
                self.assertEqual(self.wire.opens, 1)
                self.assertEqual(self.wire.closes, 0)
        self.wire.echo = False
        self.assertEqual(self.first.query(2), 0xe0)
        dedicated = FactoryClient(self.wire, address=0xe1, echo=None)
        self.assertEqual(dedicated.identify(), 2)

    def test_reopened_shared_endpoint_rechecks_capability(self):
        close_controller(self.second)
        self.wire.echo = True
        self.wire.frames.clear()
        self.second = open_shared_controller(self.b)
        self.addCleanup(close_controller, self.second)
        self.assertTrue(self.second.echo)
        self.assertEqual(self.wire.frames, [(0xe1, 0x8d, (SHARED_UART_SELECTOR,))])
        self.assertEqual(self.wire.opens, 1)

    def test_open_session_rejects_incompatible_replacement_before_using_readback(self):
        self.second.identify()
        self.wire.shared_firmware.remove(0xe1)
        self.wire.frames.clear()
        with self.assertRaises(SharedUARTFirmwareError):
            read_snapshot(self.second, monitor=True)
        self.assertEqual(self.wire.frames, [(0xe1, 0x8d, (SHARED_UART_SELECTOR,))])

    def queue_contains(self, priority):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            with self.bus.condition:
                if self.bus.waiters[priority]:
                    return
            time.sleep(.001)
        self.fail("Frame did not queue")

    def test_stop_and_lease_are_ahead_of_earlier_telemetry(self):
        with ThreadPoolExecutor(max_workers=3) as workers:
            with self.bus.access(NORMAL):
                poll = workers.submit(self.first.query, 0)
                self.queue_contains(NORMAL)
                self.second.serial_priority = LEASE
                lease = workers.submit(self.second.query, 25)
                self.queue_contains(LEASE)
                def stop():
                    with self.b.transaction(STOP, False) as port:
                        port.write(packet(0xe1, 0x8e, 0))
                        port.read(3)
                queued_stop = workers.submit(stop)
                self.queue_contains(STOP)
            for work in (poll, lease, queued_stop):
                work.result(2)
        self.assertEqual(self.wire.frames, [(0xe1, 0x8e, (0,)), (0xe1, 0x8d, (25,)), (0xe0, 0x8d, (0,))])

    def test_cancelled_motion_never_reaches_wire(self):
        cancel = Event()
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.bus.access(NORMAL):
                move = worker.submit(motion_exchange, self.second, 0xfd, [1, 0, 0, 0, 1], 1, cancel)
                self.queue_contains(NORMAL)
                cancel.set()
            with self.assertRaises(MotionCancelled):
                move.result(2)
        self.assertEqual(self.wire.frames, [])

    def test_slow_settings_are_admitted_only_with_an_exclusive_session(self):
        with self.assertRaisesRegex(SharedUARTBusy, "Disconnect"):
            self.first.exchange(0xa4, [0, 1], 1)
        self.assertFalse(self.wire.frames)
        close_controller(self.second)
        self.bus.release(self.b)
        with self.a.exclusive():
            with self.assertRaisesRegex(SharedUARTBusy, "finish"):
                self.bus.reserve(self.b.owner, 0xe1)
            self.assertEqual(self.first.exchange(0xa4, [0, 1], 1), 1)
        self.b = self.bus.reserve(self.b.owner, 0xe1)
        with self.assertRaisesRegex(SharedUARTBusy, "Address E1"):
            self.bus.reserve(self.b.owner, 0xe1)
        self.assertEqual(self.wire.frames, [(0xe0, 0xa4, (0, 1))])

    def test_no_replay_after_lost_ack_or_unplug(self):
        self.wire.silent.add(0xe1)
        with self.assertRaises(IOError):
            self.second.exchange(0xfd, [1, 0, 0, 0, 1], 1)
        self.assertEqual(self.first.query(0), 1)
        self.assertGreaterEqual(self.wire.frame_times[1]-self.wire.frame_times[0], RECOVERY_GAP)
        self.wire.fault = OSError(EIO, "unplugged")
        with self.assertRaisesRegex(IOError, "unplugged"):
            self.first.query(0)
        with self.assertRaisesRegex(IOError, "Reconnect"):
            self.second.query(0)
        self.assertEqual(self.wire.opens, 1)
        self.assertEqual(len(self.wire.frames), 3)
        self.wire.fault = None
        close_controller(self.first)
        self.first = open_shared_controller(self.a)
        self.addCleanup(close_controller, self.first)
        self.assertEqual(self.first.query(0), 1)
        with self.assertRaisesRegex(IOError, "Reconnect"):
            self.second.query(0)
        self.assertEqual(self.wire.opens, 2)
        self.assertEqual(sum(op == 0xfd for _, op, _ in self.wire.frames), 1)


@unittest.skipUnless(os.name == "posix", "PTY tests require POSIX")
class SharedSerialDeviceTests(unittest.TestCase):
    def test_two_addresses_through_pyserial(self):
        import pty
        from select import select
        import tty
        try:
            import serial
        except ImportError:
            self.skipTest("pySerial is not installed")
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        tty.setraw(slave)
        wire = SharedWire()
        end = Event()
        def serve():
            buffer = bytearray()
            while not end.is_set():
                if not select([master], [], [], .05)[0]:
                    continue
                buffer.extend(os.read(master, 128))
                # This test uses only four-byte diagnostic requests.
                while len(buffer) >= 4:
                    wire.reset_input_buffer()
                    wire.write(bytes(buffer[:4]))
                    del buffer[:4]
                    os.write(master, wire.rx)
        thread = Thread(target=serve, daemon=True)
        thread.start()
        def close_server():
            end.set()
            thread.join(1)
        self.addCleanup(close_server)
        bus = SharedUART(os.ttyname(slave), 115200, open_serial_port)
        first = open_shared_controller(bus.reserve(SimpleNamespace(controller_number=1), 0xe0))
        self.addCleanup(close_controller, first)
        second = open_shared_controller(bus.reserve(SimpleNamespace(controller_number=2), 0xe1))
        self.addCleanup(close_controller, second)
        serial_handle = bus.port
        self.assertIsInstance(serial_handle, serial.Serial)
        with ThreadPoolExecutor(max_workers=2) as workers:
            reports = [workers.submit(client.identify) for client in (first, second)]
            self.assertEqual([report.result(3) for report in reports], [1, 2])
        self.assertIs(bus.port, serial_handle)
        close_controller(first)
        self.assertTrue(serial_handle.is_open)
        self.assertEqual(second.query(2), 0xe1)
        close_controller(second)
        self.assertFalse(serial_handle.is_open)
