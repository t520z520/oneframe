"""Use Hermes' actual computer_use entry point, including its approval gate."""
import json
import os
import subprocess
import sys

from plugins.computer_use import get_active_provider
from tools.computer_use.cua_backend import CuaDriverBackend
from tools.computer_use.backend import ComputerUseBackend
import inspect
from tools.computer_use.tool import handle_computer_use


provider = get_active_provider()
assert provider.name == "oneframe" and provider.is_available()
backend_class = sys.modules[type(provider).__module__].OneFrameBackend
assert issubclass(backend_class, CuaDriverBackend)
for name, method in inspect.getmembers(ComputerUseBackend, inspect.isfunction):
    if not name.startswith("_"):
        assert inspect.signature(getattr(backend_class, name)) == inspect.signature(
            getattr(CuaDriverBackend, name)), name
print("Matched Hermes computer_use backend signatures")


def call(action, **params):
    result = handle_computer_use(dict(action=action, **params), session_id="oneframe-test")
    if isinstance(result, str):
        result = json.loads(result)
    if "error" in result or result.get("ok") is False:
        raise RuntimeError(result.get("error") or result.get("message"))
    print("Hermes", action, "OK", flush=True)
    return result


windows = call("list_windows")["windows"]
assert any(w["pid"] == int(os.environ["OF_TEST_PID"]) and
           w["title"].startswith("OneFrameTest") for w in windows)
image = call("capture", mode="som")
assert image.get("_multimodal") and "image" in str(image["content"])
if "--input" in sys.argv:
    for action, args in [("type", dict(text="HERMES")),
                         ("key", dict(keys="Return", delivery_mode="foreground"))]:
        pid = subprocess.check_output(["xdotool", "getactivewindow", "getwindowpid"])
        assert int(pid) == int(os.environ["OF_TEST_PID"])
        call(action, **args)
