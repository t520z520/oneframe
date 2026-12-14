"""Hermes computer_use provider for an explicitly launched One Frame session."""

import os
import socket
import struct
from functools import wraps
from pathlib import Path

from tools.computer_use.backend import ComputerUseProvider
from tools.computer_use.cua_backend import CuaDriverBackend, cua_driver_child_env
from tools.computer_use.cua_backend_driver import cua_driver_binary_available


def _check_session():
    from bots.desktop import placement

    if placement.resolve().where != placement.GATEWAY:
        raise RuntimeError("Run Hermes inside the selected One Frame environment")
    display = os.environ.get("ONEFRAME_DISPLAY")
    driver = cua_driver_child_env()
    key = "DISPLAY" if os.environ.get("DISPLAY") else "WAYLAND_DISPLAY"
    if (
        not display
        or display != os.environ.get(key)
        or display != driver.get(key)
        or (key == "WAYLAND_DISPLAY" and driver.get("DISPLAY"))
    ):
        raise RuntimeError("Expected a private oneframe-desktop session")
    root = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
    control = root / "observe.sock"
    if (
        not root.is_absolute()
        or not root.is_dir()
        or root.is_symlink()
        or root.stat().st_uid != os.getuid()
        or root.stat().st_mode & 0o077
        or str(control) != os.environ.get("ONEFRAME_CONTROL")
        or control.is_symlink()
        or not control.is_socket()
        or driver.get("XDG_RUNTIME_DIR") != str(root)
    ):
        raise RuntimeError("Missing or mismatched One Frame control socket")
    if key == "WAYLAND_DISPLAY":
        path = Path(display)
        if path.parent != root or path.is_symlink() or not path.is_socket():
            raise RuntimeError("Wayland display is outside the private session")
    return str(control)


def _guard(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with socket.socket(socket.AF_UNIX) as control:
            control.settimeout(2)
            current = _check_session()
            if current != self._oneframe_control:
                raise RuntimeError(
                    "One Frame session changed. Start a new Hermes session."
                )
            control.connect(current)
            control.sendall(
                b"p"
                if method.__name__ == "capture" and os.environ.get("DISPLAY")
                else b"a"
            )
            status = control.recv(1)
            if status != b"1":
                raise RuntimeError(
                    "Human has control" if status == b"H" else "One Frame unavailable"
                )
            result = method(self, *args, **kwargs)
            if method.__name__ == "capture" and os.getenv("ONEFRAME_PANEL") == "hermes":
                # Publish while still holding the action lease. Never request a
                # second image, even for AX-only or failed observations.
                try:
                    data = (result.png_b64 or "").encode("ascii")
                    with socket.socket(socket.AF_UNIX) as channel:
                        channel.settimeout(2)
                        channel.connect(current)
                        channel.sendall(b"C" + struct.pack(">I", len(data)) + data)
                        channel.recv(1)
                except (OSError, UnicodeError):
                    pass  # The optional observer cannot invalidate a CUA result.
            return result

    return call


class OneFrameBackend(CuaDriverBackend):
    def __init__(self, *, permission_mode):
        self._oneframe_control = _check_session()
        super().__init__(permission_mode=permission_mode)

    start = _guard(CuaDriverBackend.start)
    capture = _guard(CuaDriverBackend.capture)
    click = _guard(CuaDriverBackend.click)
    drag = _guard(CuaDriverBackend.drag)
    scroll = _guard(CuaDriverBackend.scroll)
    type_text = _guard(CuaDriverBackend.type_text)
    key = _guard(CuaDriverBackend.key)
    list_apps = _guard(CuaDriverBackend.list_apps)
    list_windows = _guard(CuaDriverBackend.list_windows)
    focus_app = _guard(CuaDriverBackend.focus_app)
    set_value = _guard(CuaDriverBackend.set_value)


class OneFrameProvider(ComputerUseProvider):
    name = "oneframe"
    display_name = "One Frame (CUA)"

    def is_available(self):
        try:
            _check_session()
        except (RuntimeError, KeyError, OSError):
            return False
        return cua_driver_binary_available()

    def create_backend(self, *, permission_mode):
        return OneFrameBackend(permission_mode=permission_mode)
