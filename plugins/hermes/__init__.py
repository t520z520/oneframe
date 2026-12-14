"""Hermes computer_use provider for an explicitly launched One Frame session."""
import os
import socket
from functools import wraps

from plugins.computer_use.cua import CuaDriverProvider
from tools.computer_use.cua_backend import CuaDriverBackend, cua_driver_child_env


def _check_session():
    from bots.desktop import placement
    if placement.resolve().where != placement.GATEWAY:
        raise RuntimeError("Run Hermes inside the selected One Frame environment")
    display = os.environ.get("ONEFRAME_DISPLAY")
    driver = cua_driver_child_env()
    key = "DISPLAY" if os.environ.get("DISPLAY") else "WAYLAND_DISPLAY"
    if (not display or display != os.environ.get(key) or display != driver.get(key)
            or (key == "WAYLAND_DISPLAY" and driver.get("DISPLAY"))):
        raise RuntimeError("Expected a private oneframe-desktop session")
    return os.environ["ONEFRAME_CONTROL"]


def _guard(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with socket.socket(socket.AF_UNIX) as control:
            control.settimeout(2)
            control.connect(_check_session())
            control.sendall(b"p" if method.__name__ == "capture" and os.environ.get("DISPLAY") else b"a")
            status = control.recv(1)
            if status != b"1":
                raise RuntimeError("Human has control" if status == b"H" else "One Frame unavailable")
            if os.environ.get("ONEFRAME_PANEL") == "hermes":
                from bots.desktop import lease
                lease.assert_agent_may_act()
            return method(self, *args, **kwargs)
    return call


class OneFrameBackend(CuaDriverBackend):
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


class OneFrameProvider(CuaDriverProvider):
    name = "oneframe"
    display_name = "One Frame (CUA)"

    def is_available(self):
        try:
            _check_session()
        except (RuntimeError, KeyError):
            return False
        return super().is_available()

    def create_backend(self, *, permission_mode):
        _check_session()
        return OneFrameBackend(permission_mode=permission_mode)


def register(ctx):
    ctx.register_computer_use_provider(OneFrameProvider())
