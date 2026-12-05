"""Controller windows and ownership of dedicated and shared serial ports."""
import hashlib
import os
import tkinter as tk
from .shared_uart import SharedUART, SharedUARTBusy


def port_key(device):
    name = device[4:] if device.startswith("\\\\.\\") else device
    if name[:3].upper() == "COM" and name[3:].isascii() and name[3:].isdigit():
        return "COM" + (name[3:].lstrip("0") or "0")
    return os.path.realpath(device)


class ControllerWindows:
    def __init__(self, root, studio, preferences_path, **studio_options):
        self.root = root
        self.studio = studio
        self.preferences_path = preferences_path
        self.studio_options = studio_options
        self.sessions = {}
        self.ports = {}
        self.root.withdraw()
        self.default_exception_handler = root.report_callback_exception
        root.report_callback_exception = self.report_callback_exception

    def open(self, source=None):
        number = next(i for i in range(1, len(self.sessions) + 2) if i not in self.sessions)
        path = self.preferences_path
        if number != 1:
            path = path.parent / "controllers" / str(number) / path.name
        window = tk.Toplevel(self.root)
        try:
            session = self.studio(window, preferences_path=path, controller_windows=self,
                                  controller_number=number, **self.studio_options)
        except Exception:
            window.destroy()
            raise
        self.sessions[number] = session
        endpoint = getattr(source, "shared_endpoint", None)
        if endpoint is not None:
            session.port.set(source.port.get())
            session.native_baud.set(str(endpoint.baudrate))
            session.shared_uart.set(True)
            address = next((i for i in range(0xe0, 0xea) if i not in endpoint.bus.claims), None)
            if address is not None:
                session.native_address.set("{:02X}".format(address))
                session.message.set("Select this controller's configured address on the shared adapter, then Connect.")
            else:
                session.message.set("All addresses on this adapter are in use. Select a different serial port.")
        return session

    def close(self, session):
        self.release(session)
        del self.sessions[session.controller_number]
        session.root.destroy()
        if not self.sessions:
            self.root.quit()

    def claim(self, session, device, *, address=None, baud=None, open_port=None):
        key = port_key(device)
        owner = self.ports.get(key)
        if session.serial_port is not None and session.serial_port != key:
            session.message.set("Disconnect this controller before changing serial adapters.")
            return False
        if isinstance(owner, SharedUART):
            if address is None:
                session.message.set("{} is in shared-adapter mode. Select Shared adapter to add a controller.".format(device))
                return False
            if baud != owner.baud:
                session.message.set("{} uses {} baud. Select that rate for every controller on this adapter.".format(device, owner.baud))
                return False
        elif owner is not None and owner is not session:
            session.message.set("{} is open in Controller {}. Choose another adapter, or reconnect Controller {} in shared-adapter mode.".format(
                device, owner.controller_number, owner.controller_number))
            return False
        elif address is not None:
            owner = SharedUART(device, baud, open_port)
        if address is not None:
            try:
                session.shared_endpoint = owner.reserve(session, address)
            except SharedUARTBusy as exc:
                session.message.set(str(exc))
                return False
        else:
            owner = session
        self.ports[key] = owner
        session.serial_port = key
        return True

    def release(self, session):
        if session.serial_port is not None:
            owner = self.ports[session.serial_port]
            endpoint = session.shared_endpoint
            if endpoint is None or owner.release(endpoint):
                del self.ports[session.serial_port]
            session.serial_port = None
            session.shared_endpoint = None

    def report_callback_exception(self, kind, value, tb):
        # Tk reports callback errors on the hidden root. The registered
        # widget identifies the owning window even when another has focus.
        callback = tb.tb_frame.f_locals.get("self") if tb else None
        widget = getattr(callback, "widget", None)
        while isinstance(widget, tk.Misc):
            for session in self.sessions.values():
                if widget is session.root:
                    session.log_ui_exception(kind, value, tb)
                    return
            widget = widget.master
        self.default_exception_handler(kind, value, tb)


def mode_profile_path(preferences_path, device, address):
    """Scope secondary-window automatic mode restoration to its endpoint."""
    endpoint = os.fsencode(port_key(device)) + b"\0" + address.upper().encode("ascii")
    return preferences_path.parent / "endpoints" / hashlib.sha256(endpoint).hexdigest()[:32] / "native-mode-profiles.json"
