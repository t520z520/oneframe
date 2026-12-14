"""Exercise the installed OpenClaw Gateway computer worker without a model."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import uuid
import base64

worker = Path(sys.argv[1]) / "dist/gateway/desktop/computer.worker.js"
def launch():
    return sp.Popen(["node", str(worker.resolve())], stdin=sp.PIPE, stdout=sp.PIPE, text=True)


host = launch()
execution = str(uuid.uuid4())


def send(**request):
    print(json.dumps(request), file=host.stdin, flush=True)


def receive():
    line = host.stdout.readline()
    if not line:
        raise RuntimeError("Computer worker disconnected")
    result = json.loads(line)
    if result["type"] == "error":
        raise RuntimeError(result["message"])
    return result


def invoke(command="computer.act", **params):
    ident = str(uuid.uuid4())
    send(type="invoke", id=ident, command=command,
         paramsJSON=json.dumps(dict(executionId=execution, **params)))
    message = receive()
    assert message["id"] == ident
    result = json.loads(message["payload"])
    assert result.get("ok", True), result.get("error")
    print(command, params.get("action", "capture"), "OK",flush=True)
    return result


try:
    send(type="start", pluginIds=["cua-computer"])
    baseline = receive()["computerUse"]
    send(type="stop")
    host.stdin.close()
    assert host.wait(timeout=10) == 0
    os.environ["OPENCLAW_CONFIG_PATH"] = os.environ["OF_TEST_CONFIG"]
    host = launch()
    send(type="start", pluginIds=["oneframe"])
    ready = receive()
    assert ready["type"] == "ready"
    for key in ("actions", "features", "targets", "observations", "deliveryModes"):
        if ready["computerUse"][key] != baseline[key]:
            raise RuntimeError(f"OpenClaw capability mismatch in {key}")
    print("Matched OpenClaw actions", len(ready["computerUse"]["actions"]), flush=True)
    frame = invoke("screen.snapshot", format="png")
    assert base64.b64decode(frame["base64"]).startswith(b"\x89PNG")
    windows = invoke(action="list_windows")["details"]["windows"]
    target = next(w for w in windows if w["title"].startswith("OneFrameTest"))
    invoke(action="get_recording_state")
    invoke(action="list_apps")
    invoke(action="get_cursor_position")
    invoke(action="get_accessibility_tree")
    invoke(action="get_window_state", windowRef=target["windowRef"], includeScreenshot=True)
    frame = invoke("screen.snapshot", format="png")
    if "--input" in sys.argv:
        def check():
            pid = sp.check_output(["xdotool", "getactivewindow", "getwindowpid"]).strip()
            assert int(pid) == int(os.environ["OF_TEST_PID"])
        check()
        b = target["bounds"]
        invoke(action="start_recording", recordVideo=False)
        invoke(action="mouse_move", x=b["x"] + 100, y=b["y"] + 90,
               refWidth=frame["width"], displayFrameId=frame["displayFrameId"])
        check()
        recording = invoke(action="stop_recording")["details"]
        invoke(action="replay_trajectory", resourceHandle=recording["resourceHandle"])
        check()
        invoke(action="type", text="OPENCLAW")
        check()
        invoke(action="key", keys="Return")
finally:
    if host.poll() is None:
        send(type="stop", execution={"executionId":execution, "reason":"test-complete"})
        host.stdin.close()
        try:
            host.wait(timeout=10)
        except sp.TimeoutExpired:
            host.kill()
            host.wait()
            raise
