"""Use Hermes' actual computer_use entry point, including its approval gate."""

import inspect
import json
import os
import socket
import subprocess
import sys
import time
from unittest.mock import patch

from bots.desktop import runtime, thumbnail
from plugins.computer_use import get_active_provider
from tools.computer_use.backend import ComputerUseBackend
from tools.computer_use.cua_backend import CuaDriverBackend
from tools.computer_use.tool import handle_computer_use


def core_functions():
    return (
        runtime.status,
        runtime.is_running,
        runtime.desktop_env,
        thumbnail.thumbnail_data_url,
    )


original = core_functions()
provider = get_active_provider()
assert original == core_functions()
assert provider.name == "oneframe" and provider.is_available()
for key in ("ONEFRAME_DISPLAY", "ONEFRAME_CONTROL", "XDG_RUNTIME_DIR"):
    with patch.dict(os.environ, {key: "/not-a-oneframe-session"}):
        assert not provider.is_available(), key
        try:
            provider.create_backend(permission_mode="standard")
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"accepted invalid {key}")
print("Rejected mismatched display, control socket and runtime")
backend_class = sys.modules[type(provider).__module__].OneFrameBackend
assert issubclass(backend_class, CuaDriverBackend)
for name, method in inspect.getmembers(ComputerUseBackend, inspect.isfunction):
    if not name.startswith("_"):
        assert inspect.signature(getattr(backend_class, name)) == inspect.signature(
            getattr(CuaDriverBackend, name)
        ), name
print("Matched Hermes computer_use backend signatures")


def call(action, **params):
    result = handle_computer_use(
        dict(action=action, **params), session_id="oneframe-test"
    )
    if isinstance(result, str):
        result = json.loads(result)
    if "error" in result or result.get("ok") is False:
        raise RuntimeError(result.get("error") or result.get("message"))
    print("Hermes", action, "OK", flush=True)
    return result


windows = call("list_windows")["windows"]
assert any(
    w["pid"] == int(os.environ["OF_TEST_PID"]) and w["title"].startswith("OneFrameTest")
    for w in windows
)
image = call("capture", mode="som")
assert image.get("_multimodal") and "image" in str(image["content"])
if os.getenv("ONEFRAME_VNC") and "--takeover" in sys.argv:
    with socket.socket(socket.AF_UNIX) as viewer:
        viewer.settimeout(8)
        viewer.connect(os.environ["ONEFRAME_VNC"])
        assert viewer.recv(12, socket.MSG_WAITALL) == b"RFB 003.008\n"
        for action in ("list_windows", "capture"):
            try:
                call(action)
            except RuntimeError as err:
                assert "human has control" in str(err).lower(), err
            else:
                raise AssertionError("Hermes acted during human takeover")
    for _ in range(50):
        try:
            call("list_windows")
            break
        except RuntimeError as err:
            if "human has control" not in str(err).lower():
                raise
            time.sleep(0.1)
    else:
        raise AssertionError("Hermes failed to resume")
    print("Human takeover blocked the provider and disconnect restored it")
assert original == core_functions()
if "--input" in sys.argv:
    for action, args in [
        ("type", {"text": "HERMES"}),
        ("key", {"keys": "Return", "delivery_mode": "foreground"}),
    ]:
        pid = subprocess.check_output(["xdotool", "getactivewindow", "getwindowpid"])
        assert int(pid) == int(os.environ["OF_TEST_PID"])
        call(action, **args)
