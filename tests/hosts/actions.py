"""Exercise the installed OpenClaw Gateway computer worker without a model."""

import base64
import socket
import http.server
import json
import os
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

worker = Path(sys.argv[1]) / "dist/gateway/desktop/computer.worker.js"


def launch():
    return sp.Popen(
        ["node", str(worker.resolve())], stdin=sp.PIPE, stdout=sp.PIPE, text=True
    )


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


passed = set()


def invoke(action, **params):
    ident = str(uuid.uuid4())
    command = "screen.snapshot" if action == "screenshot" else "computer.act"
    if action != "screenshot":
        params["action"] = action
    send(
        type="invoke",
        id=ident,
        command=command,
        paramsJSON=json.dumps(dict(executionId=execution, **params)),
    )
    message = receive()
    assert message["id"] == ident, action
    result = json.loads(message["payload"])
    assert result.get("ok", True) and result.get("effect") != "suspected_noop", action
    passed.add(action)
    print("response", action, flush=True)
    return result


def wait_for(predicate, description):
    for _ in range(100):
        if predicate():
            return
        time.sleep(0.035)
    raise AssertionError(description)


def windows():
    return invoke("list_windows")["details"]["windows"]


def apps():
    return invoke("list_apps")["details"]["apps"]


native = not os.getenv("DISPLAY")


def info():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(os.environ["ONEFRAME_CONTROL"])
        sock.sendall(b"i")
        return json.load(sock.makefile())


def focus():
    if native:
        return next((v["pid"] for v in info()["views"] if v["active"]), None)
    return int(sp.check_output(["xdotool", "getactivewindow", "getwindowpid"]))


def desktop(app, events):
    frame = invoke("screenshot", format="png", maxWidth=1280)
    assert base64.b64decode(frame["base64"]).startswith(b"\x89PNG")

    wait_for(
        lambda: any(w["title"].startswith("OneFrameTest") for w in windows()),
        "GTK window",
    )
    target = next(w for w in windows() if w["title"].startswith("OneFrameTest"))
    ref = target["windowRef"]
    assert native and os.environ["WAYLAND_DISPLAY"] == os.environ["ONEFRAME_DISPLAY"]
    entries = apps()
    probe = next(a for a in entries if a["name"] == name and not a["running"])
    invoke("launch_app", app=probe["app"])
    wait_for(
        lambda: any(w["title"].startswith(name) for w in windows()),
        "app failed to open",
    )
    pid = (
        next(
            v["pid"]
            for v in info()["views"]
            if bytes.fromhex(v["titleHex"]).decode() == name
        )
        if native
        else int(
            sp.check_output(
                ["xdotool", "search", "--name", "^" + name + "$", "getwindowpid"]
            )
        )
    )
    assert ("--title=" + name).encode() in Path(f"/proc/{pid}/cmdline").read_bytes()
    assert Path(f"/proc/{pid}/exe").resolve() == Path.home() / name
    matches = [b for b in apps() if b["name"] == name and b["running"]]
    assert len(matches) == 1
    live = matches[0]
    invoke("bring_to_front", windowRef=ref)
    wait_for(lambda: focus() == app.pid, "fixture focus")
    invoke("kill_app", app=live["app"])
    wait_for(
        lambda: all(not w["title"].startswith(name) for w in windows()),
        "app still open",
    )
    assert "effectiveScope" in invoke("escalate_scope", reason="other")["details"]
    processes = invoke("get_accessibility_tree")["details"]["processes"]
    assert any(p.get("pid") == app.pid for p in processes)

    def observe():
        o = invoke("get_window_state", windowRef=ref, includeScreenshot=True)[
            "observation"
        ]

        assert o["base64"] and o["kind"] == "window"
        return o

    o = observe()
    field = next(e for e in o["elements"] if e["role"] == "text")
    invoke(
        "set_value",
        windowRef=ref,
        elementRef=field["elementRef"],
        observationId=o["observationId"],
        value="SET",
    )
    wait_for(lambda: "VALUE SET" in events.read_text(), "set_value")
    zoom = invoke(
        "zoom",
        windowRef=ref,
        observationId=o["observationId"],
        x1=10,
        y1=10,
        x2=120,
        y2=120,
    )["observation"]
    assert zoom["base64"] and zoom["width"] < o["width"]
    invoke("invoke_menu", windowRef=ref, path=["Test", "Mark"])
    wait_for(lambda: "MARK" in events.read_text(), "menu activation")
    assert focus() == app.pid
    invoke("type", text="VALUE")
    wait_for(
        lambda: "VALUESET" in events.read_text() or "SETVALUE" in events.read_text(),
        "text",
    )
    assert focus() == app.pid
    invoke("key", keys="Return")
    wait_for(lambda: "ENTER" in events.read_text(), "key")
    frame = invoke("screenshot", format="png", maxWidth=1280)
    assert frame["width"] == 1280
    kw = dict(
        x=250, y=200, refWidth=frame["width"], displayFrameId=frame["displayFrameId"]
    )
    invoke("mouse_move", **kw)
    pos = invoke("get_cursor_position")["details"]
    assert (pos["x"], pos["y"]) == (250, 200)
    invoke("start_recording", recordVideo=False)
    assert invoke("get_recording_state")["details"]["recording"]
    invoke("type", text="QQ")
    wait_for(
        lambda: "QQ" in events.read_text() and "QQQQ" not in events.read_text(),
        "recorded typing",
    )
    rec = invoke("stop_recording")["details"]
    replay = invoke("replay_trajectory", resourceHandle=rec["resourceHandle"])[
        "details"
    ]
    assert replay["succeeded"] >= 1 and replay["failed"] == 0
    wait_for(lambda: "QQQQ" in events.read_text(), "typing replay")
    for action, event, count in [
        ("left_click", "button-press 1", 1),
        ("middle_click", "button-press 2", 1),
        ("right_click", "button-press 3", 1),
        ("double_click", "button-press 1", 2),
        ("triple_click", "button-press 1", 3),
        ("left_mouse_down", "button-press 1", 1),
        ("left_mouse_up", "button-release 1", 1),
        ("left_click_drag", "motion-notify", 1),
        ("scroll", "scroll", 1),
    ]:
        assert focus() == app.pid
        params = kw.copy()
        if action.startswith("left_mouse"):
            params = dict(
                windowRef=ref, observationId=observe()["observationId"], x=250, y=200
            )
        if action == "left_click_drag":
            params.update(fromX=220, fromY=180)
        if action == "scroll":
            params.update(scrollAmount=1, scrollDirection="down")
        offset = events.stat().st_size
        invoke(action, **params)

        def delivered():
            log = events.read_text()[offset:]
            if action == "left_click_drag":
                return (
                    "button-press 1" in log
                    and "motion-notify" in log
                    and "button-release 1" in log
                )
            return log.count(event) >= count

        wait_for(delivered, action)


requests = set()


class Local(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        requests.add(self.path)
        self.send_response(200)
        if self.path == "/file":
            self.send_header("Content-Disposition", "attachment; filename=proof.txt")
            data = b"oneframe"
        else:
            self.send_header("Content-Type", "text/html")
            data = b"""<style>input,a{display:block;height:50px;width:300px}</style><title>Frame</title><input aria-label="Write" oninput="fetch('/value/'+this.value)" onmouseover="fetch('/hover')"><input type=button aria-label=Press onclick="fetch('/clicked');alert('OneFrame')"><a download href="/file">Save</a><input type=file aria-label="Upload" onchange="this.files[0].text().then(t=>fetch('/upload/'+t))">"""
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def web_test(home):
    browser = sp.Popen(
        [
            "chromium",
            "--disable-gpu",
            "--ozone-platform=wayland" if native else "--ozone-platform=x11",
            "--disable-background-networking",
            "--no-first-run",
            "--user-data-dir=" + str(home / "profile"),
            "about:blank",
        ],
        stderr=sp.DEVNULL,
    )
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Local)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        wait_for(lambda: any("Chromium" in w["title"] for w in windows()), "Chromium")
        win = next(w for w in windows() if "Chromium" in w["title"])
        prep = invoke("browser_prepare", windowRef=win["windowRef"])["details"]
        assert prep["prepared"]

        def own():
            return next(
                (w for w in windows() if w["title"].startswith(prep["title"])), None
            )

        wait_for(own, "isolated browser")
        assert any(
            prep["title"] in bytes.fromhex(v["titleHex"]).decode()
            for v in info()["views"]
        )
        binding = invoke("get_browser_state", windowRef=own()["windowRef"])["details"]
        page = dict(
            browserRef=binding["browserRef"], pageRef=binding["pages"][0]["pageRef"]
        )
        url = "http://127.0.0.1:%s/" % web.server_port
        assert invoke("browser_navigate", **page, url=url)["details"]["url"] == url

        def element(label):
            snap = invoke("get_browser_state", **page, includeScreenshot=False)
            el = next(e for e in snap["details"]["elements"] if e["label"] == label)
            return dict(
                **page,
                observationId=snap["observation"]["observationId"],
                elementRef=el["elementRef"],
            )

        def refused(action, expected, **params):
            try:
                invoke(action, **params)
            except RuntimeError as error:
                assert expected in str(error), error
            else:
                raise AssertionError("Unexpected success " + action)

        stale = element("Write")
        invoke("browser_type", **stale, text="oneframe")
        refused("browser_type", "Refresh", **stale, text="stale")
        invoke("browser_pointer", **element("Write"), pointerAction="hover")
        invoke("browser_click", **element("Press"), inputRoute="dom_event")

        def dialog():
            return invoke("browser_dialog", **page, dialogAction="inspect")["details"]

        wait_for(lambda: dialog()["present"], "browser dialog")
        alert = dialog()
        assert alert["message"] == "OneFrame"
        invoke(
            "browser_dialog",
            **page,
            dialogAction="accept",
            dialogRef=alert["dialogRef"],
        )
        assert not dialog()["present"]
        download = invoke("browser_download", **element("Save"))["details"]
        assert download["size"] == 8
        refused(
            "browser_set_input_files",
            "Unknown file",
            **element("Upload"),
            resourceHandles=["openclaw:computer-resource:v1:" + str(uuid.uuid4())],
        )
        invoke(
            "browser_set_input_files",
            **element("Upload"),
            resourceHandles=download["fileResourceHandles"],
        )
        expected = {
            "/",
            "/value/oneframe",
            "/hover",
            "/clicked",
            "/file",
            "/upload/oneframe",
        }
        wait_for(
            lambda: expected <= requests,
            "missing callbacks " + str(expected - requests),
        )
    finally:
        browser.terminate()
        browser.wait(timeout=10)
        web.shutdown()
        web.server_close()


if __name__ == "__main__":
    if (
        os.getuid() == 0
        or not os.getenv("ONEFRAME_CONTROL")
        or not os.getenv("ONEFRAME_DISPLAY")
    ):
        sys.exit("Run the desktop action test as an ordinary user")
    name = "OFProbe" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp)
        config = home / "openclaw.json"
        config.write_text(
            json.dumps(
                {
                    "plugins": {
                        "allow": ["oneframe"],
                        "load": {"paths": [os.environ["ONEFRAME_TEST_PLUGIN"]]},
                        "entries": {
                            "oneframe": {
                                "enabled": True,
                                "config": {
                                    "isolatedChromium": shutil.which("chromium")
                                },
                            },
                            "cua-computer": {"enabled": False},
                        },
                    }
                }
            )
        )
        os.environ.update(
            XDG_DATA_HOME=str(home / ".local/share"),
            HOME=temp,
            OPENCLAW_HOME=temp,
            OPENCLAW_CONFIG_PATH=str(config),
            GSETTINGS_BACKEND="memory",
            CUA_DRIVER_RS_TELEMETRY_ENABLED="0",
        )
        desktop_file = home / ".local/share/applications/probe.desktop"
        desktop_file.parent.mkdir(parents=True)
        # CUA associates desktop entries with processes by executable name.
        # Give this fixture a unique executable even if another user runs Yad.
        executable = home / name
        yad = Path(shutil.which("yad"))
        binary = yad.with_name(".yad-wrapped")
        shutil.copy(binary if binary.exists() else yad, executable)
        desktop_file.write_text(
            f"[Desktop Entry]\nType=Application\nName={name}\nExec={executable} --entry --title={name}\n"
        )
        events = home / "events"
        with events.open("w") as log:
            app = sp.Popen(
                [
                    os.environ["OF_FIXTURE_PYTHON"],
                    str(Path(__file__).with_name("fixture.py")),
                ],
                stdout=log,
            )
        host = launch()
        try:
            send(type="start", pluginIds=["oneframe"])
            advertised = receive()["computerUse"]["actions"]
            assert len(advertised) == 38
            desktop(app, events)
            web_test(home)
            assert passed == set(advertised), set(advertised) - passed
            print("PASS", len(passed), sorted(passed), flush=True)
        finally:
            app.terminate()
            app.wait(timeout=5)
            if host.poll() is None:
                send(
                    type="stop",
                    execution={"executionId": execution, "reason": "test-complete"},
                )
                host.stdin.close()
                assert host.wait(timeout=12) == 0
