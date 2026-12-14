"""Private Chromium sessions, one binary and the same CDP capture path."""

import argparse
import base64
import json
import os
import select
import subprocess as sp
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path

from benchmarks.compare import cpu, gpu_delta, meter, stop
from oneframe import Display


class CDP:
    def __init__(self, process, tx, rx):
        self.process, self.tx, self.rx = process, tx, rx
        self.n, self.pending = 0, bytearray()
        self.session = None

    def call(self, method, params=None, root=False):
        self.n += 1
        obj = dict(id=self.n, method=method, params=params or {})
        if self.session and not root:
            obj["sessionId"] = self.session
        payload = json.dumps(obj).encode() + b"\0"
        while payload:
            payload = payload[os.write(self.tx, payload) :]
        end = time.monotonic() + 10
        while True:
            while b"\0" not in self.pending:
                if not select.select([self.rx], [], [], max(0, end - time.monotonic()))[
                    0
                ]:
                    raise TimeoutError(method)
                data = os.read(self.rx, 262144)
                if not data:
                    raise RuntimeError(f"Chromium pipe closed at {method}")
                self.pending.extend(data)
            line, _, self.pending = self.pending.partition(b"\0")
            msg = json.loads(line)
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]

    def js(self, expression):
        result = self.call(
            "Runtime.evaluate", dict(expression=expression, returnByValue=True)
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"]["text"])
        return result["result"].get("value")


@contextmanager
def browser(backend, logpath, flags):
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp")))
        log = stack.enter_context(logpath.open("wb"))
        env = dict(
            os.environ,
            XDG_RUNTIME_DIR=str(tmp),
            HOME=str(tmp),
            XDG_CONFIG_HOME=str(tmp / "config"),
            XDG_CACHE_HOME=str(tmp / "cache"),
        )
        for key in (
            "WAYLAND_SOCKET",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XDG_SESSION_TYPE",
            "DBUS_SESSION_BUS_ADDRESS",
        ):
            env.pop(key, None)
        display = server = None
        if backend == "weston":
            env.update(WAYLAND_DISPLAY="baseline", XDG_SESSION_TYPE="wayland")
            seat = Path(__file__).resolve().parents[2] / "build/seat.so"
            server = sp.Popen(
                [
                    "weston",
                    "-B",
                    "headless",
                    "--renderer=pixman",
                    "--shell=kiosk-shell.so",
                    "--modules=" + str(seat),
                    "--width=1024",
                    "--height=768",
                    "--no-config",
                    "-S",
                    "baseline",
                    "-i",
                    "0",
                ],
                env=env,
                stdout=log,
                stderr=log,
            )
            stack.callback(stop, server)
            for _ in range(300):
                if (tmp / "baseline").is_socket():
                    break
                time.sleep(0.01)
            platform = ["--ozone-platform=wayland"]
        elif backend in ("oneframe", "preview"):
            display = stack.enter_context(Display(1024, 768, pacing=False))
            server = display._server
            for key in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE"):
                env[key] = display.env[key]
            platform = ["--ozone-platform=wayland"]
        elif backend in ("xvfb", "headless-glx"):
            rx, tx = os.pipe()
            stack.callback(os.close, rx)
            extra = (
                ["-xkbdir", os.environ["XKB_CONFIG_ROOT"]]
                if "XKB_CONFIG_ROOT" in env
                else []
            )
            server = sp.Popen(
                [
                    env.get("XVFB", "Xvfb"),
                    "-displayfd",
                    str(tx),
                    "-screen",
                    "0",
                    "1024x768x24",
                    "-nolisten",
                    "tcp",
                    "-nolisten",
                    "unix",
                    *extra,
                ],
                pass_fds=(tx,),
                env=env,
                cwd=env.get("XVFB_CWD"),
                stdout=log,
                stderr=log,
            )
            stack.callback(stop, server)
            os.close(tx)
            if not select.select([rx], [], [], 4)[0]:
                raise RuntimeError("Xvfb startup timeout")
            env["DISPLAY"] = ":" + str(int(os.read(rx, 128)))
            env["XDG_SESSION_TYPE"] = "x11"
            platform = (
                ["--headless=new", "--enable-gpu", "--use-angle=gl"]
                if backend == "headless-glx"
                else ["--ozone-platform=x11"]
            )
        else:
            platform = ["--headless=new"]
        args = [
            env.get("CHROME", "chromium"),
            *platform,
            "--remote-debugging-pipe",
            "--user-data-dir=" + str(tmp / "profile"),
            "--no-first-run",
            "--no-default-browser-check",
            "--no-proxy-server",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            "--disable-default-apps",
            "--disable-extensions",
            "--disable-breakpad",
            "--disable-dev-shm-usage",
            "--window-size=1024,768",
            "--force-device-scale-factor=1",
            "--host-resolver-rules=MAP * ~NOTFOUND",
            *flags,
            "about:blank",
        ]
        cr, tx = os.pipe()
        rx, cw = os.pipe()
        stack.callback(os.close, rx)
        stack.callback(os.close, tx)
        # Chromium receives CDP requests on descriptor 3 and answers on 4.
        wrapper = (
            "import os,sys,fcntl; a,b=map(int,sys.argv[1:3]); "
            "r,w=[fcntl.fcntl(fd,fcntl.F_DUPFD_CLOEXEC,8) for fd in (a,b)]; os.dup2(r,3); os.dup2(w,4); "
            "os.execvp(sys.argv[3],sys.argv[3:])"
        )
        p = sp.Popen(
            [sys.executable, "-c", wrapper, str(cr), str(cw), *args],
            env=env,
            pass_fds=(cr, cw),
            stdout=log,
            stderr=log,
        )
        os.close(cr)
        os.close(cw)
        stack.callback(stop, p)
        c = CDP(p, tx, rx)
        info = c.call("Browser.getVersion")
        tab = next(
            t for t in c.call("Target.getTargets")["targetInfos"] if t["type"] == "page"
        )
        c.session = c.call(
            "Target.attachToTarget", dict(targetId=tab["targetId"], flatten=True)
        )["sessionId"]
        c.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=800, height=600, mobile=False, deviceScaleFactor=1),
        )
        c.vnc = None
        if backend == "preview":
            path = str(tmp / "preview.sock")
            c.vnc = sp.Popen(
                ["wayvnc", "-C", "/dev/null", "-R", "-d", "-u", path],
                env=env,
                stdout=log,
                stderr=log,
            )
            stack.callback(stop, c.vnc)
            for _ in range(300):
                if Path(path).is_socket():
                    break
                time.sleep(0.01)
            c.viewer = sp.Popen(
                [sys.executable, str(Path(__file__).with_name("viewer.py")), path],
                stdout=sp.PIPE,
                stderr=log,
                bufsize=0,
            )
            stack.callback(stop, c.viewer)
            if (
                not select.select([c.viewer.stdout], [], [], 8)[0]
                or not c.viewer.stdout.readline()
            ):
                raise RuntimeError("No WayVNC frames")
            os.set_blocking(c.viewer.stdout.fileno(), False)
        yield c, display, server, info["product"]
        c.call("Browser.close", root=True)
        p.wait(timeout=5)


def inspect_png(png):
    import struct
    import zlib

    w, h, depth, color = struct.unpack_from(">IIBB", png, 16)
    if (w, h, depth) != (800, 600, 8) or color not in (2, 6):
        raise ValueError(f"Unexpected screenshot {w} {h} {depth} {color}")
    offset = 8
    while png[offset + 4 : offset + 8] != b"IDAT":
        if offset + 8 > len(png):
            raise ValueError("Missing PNG data")
        offset += 12 + struct.unpack_from(">I", png, offset)[0]
    # The first RGB triple has no prior neighbours for any PNG filter.
    raw = zlib.decompressobj().decompress(png[offset + 8 : offset + 1032], 4)
    if raw[2:] != bytes([101, 202]):
        raise ValueError(f"Marker missing {raw!r}")
    return raw[1]


def capture(c, d):
    if d:
        d.step(0.1)
    return base64.b64decode(
        c.call("Page.captureScreenshot", dict(format="png", fromSurface=True))["data"]
    )


def trial(backend, case, i, sample, args):
    folder = args.out
    name = f"{case}-{backend}-{i}"
    flags = ["--no-sandbox"] if args.unsandboxed else []
    if case in ("cpu2d", "idle"):
        flags.append("--disable-gpu")
    with browser(backend, folder / (name + ".log"), flags) as (c, d, s, version):
        if d:
            for _ in range(8):
                d.step(0.03)
                time.sleep(0.025)
        scene = Path(__file__).with_name("scene.js").read_text()
        context, visibility, w, h = c.js(scene + "(" + json.dumps(case) + ")")
        if [visibility, w, h] != ["visible", 800, 600]:
            raise RuntimeError(f"Unexpected viewport: {visibility}, {w}x{h}")
        for _ in range(2):
            time.sleep(0.35)
            capture(c, d)
        time.sleep(0.35)
        gpu = c.call("SystemInfo.getInfo", root=True)["gpu"]
        renderer = gpu["auxAttributes"].get("glRenderer")
        features = {
            k: gpu["featureStatus"].get(k)
            for k in ("gpu_compositing", "rasterization", "webgl")
        }

        def times():
            return (
                cpu(c.process.pid),
                cpu(s.pid) if s else 0,
                time.process_time(),
                cpu(c.vnc.pid) if c.vnc else 0,
            )

        frame0 = c.js("framesPainted")
        start_stats = d.stats() if d else {}
        g0 = sample()
        if c.vnc:
            c.viewer.stdout.read()
        cpu0 = times()
        start = time.monotonic()
        latency, markers, hashes = [], [], []
        # Each five-second run uses five fixed deadlines, regardless of capture latency.
        for n in range(args.seconds):
            time.sleep(max(0, start + n + 0.5 - time.monotonic()))
            t = time.monotonic()
            data = capture(c, d)
            latency.append(round((time.monotonic() - t) * 1000, 3))
            markers.append(inspect_png(data))
            hashes.append(sha256(data).hexdigest())
        time.sleep(max(0, start + args.seconds - time.monotonic()))
        elapsed = time.monotonic() - start
        cpu1 = times()
        updates = (c.viewer.stdout.read() or b"").count(b"\n") if c.vnc else None
        if c.vnc and case == "cpu2d" and updates < args.seconds:
            raise RuntimeError("Stalled preview")
        if c.vnc and c.viewer.poll() is not None:
            raise RuntimeError("Lost preview")
        g1 = sample()
        frame1 = c.js("framesPainted")
        end_stats = d.stats() if d else {}
        (folder / (name + ".png")).write_bytes(data)
        parts = [round(100 * (b - a) / elapsed, 4) for a, b in zip(cpu0, cpu1)]
        return dict(
            case=case,
            backend=backend,
            trial=i,
            version=version,
            seconds=round(elapsed, 4),
            cpu_pct=round(sum(parts), 4),
            browser_pct=parts[0],
            display_pct=parts[1],
            controller_pct=parts[2],
            vnc_pct=parts[3],
            preview_frames=updates,
            gpu_pct=gpu_delta(g0, g1) if "D3D12" in (renderer or "") else None,
            gpu_start=g0,
            gpu_end=g1,
            renderer=renderer,
            features=features,
            webgl=context,
            latency_ms=latency,
            markers=markers,
            distinct=len(set(hashes)),
            raf=frame1 - frame0,
            buffers=end_stats.get("buffers", 0) - start_stats.get("buffers", 0)
            if d
            else None,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wsl-gpu", action="store_true")
    parser.add_argument(
        "--unsandboxed", action="store_true", help="Isolated local test pages only"
    )
    parser.add_argument("--out", type=Path, default=Path("build/chromium"))
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--cases",
        nargs="+",
        choices=["webgl", "canvas", "idle", "cpu2d"],
        default=["webgl", "canvas", "idle", "cpu2d"],
    )
    parser.add_argument(
        "--backends",
        nargs="+",
        choices=["weston", "preview", "oneframe", "xvfb", "headless", "headless-glx"],
        default=["oneframe", "xvfb", "headless"],
    )
    a = parser.parse_args()
    if min(a.seconds, a.repeats) < 1:
        parser.error("Use positive --seconds and --repeats")
    a.out.mkdir(exist_ok=True, parents=True)
    with meter(a.wsl_gpu) as sample, (a.out / "raw.jsonl").open("w") as f:
        for i in range(a.repeats):
            for case in a.cases:
                for backend in (
                    a.backends[i % len(a.backends) :]
                    + a.backends[: i % len(a.backends)]
                ):
                    row = trial(backend, case, i + 1, sample, a)
                    print(json.dumps(row), file=f, flush=True)
                    print(
                        case,
                        backend,
                        row["cpu_pct"],
                        row["gpu_pct"],
                        row["raf"],
                        row["markers"],
                        flush=True,
                    )
