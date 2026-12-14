"""A synchronous controller for one private One Frame display (Linux, Python 3.10+)."""
import argparse
import base64
import sys
import json
import math
import os
import struct
from pathlib import Path
import subprocess
import tempfile
import time

from .pacing import configure


def server_path():
    local = Path(__file__).resolve().parents[2] / "build/oneframed"
    return os.environ.get("ONEFRAME_SERVER") or (local if local.is_file() else "oneframed")


class Display:
    """Single caller. All client processes launched here belong to this session."""

    def __init__(self, width=1280, height=720, *, pacing=True):
        self._runtime = tempfile.TemporaryDirectory(prefix="oneframe-", dir="/tmp")
        self.env = dict(os.environ, XDG_RUNTIME_DIR=self._runtime.name,
                        WAYLAND_DISPLAY="oneframe-0", XDG_SESSION_TYPE="wayland")
        for name in ("DISPLAY", "WAYLAND_SOCKET"):
            self.env.pop(name, None)
        self._png = None
        self._clients = []
        self._server = None
        try:
            self._server = subprocess.Popen(
                [server_path(), str(width), str(height)],
                env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self._request(b"")
            if pacing:
                configure(self.env)
        except BaseException:
            self.close()
            raise

    def _request(self, command):
        if self._server is None:
            raise RuntimeError("Display closed")
        self._server.stdin.write(command)
        self._server.stdin.flush()
        line = self._server.stdout.readline()
        if not line:
            raise RuntimeError("oneframed stopped unexpectedly")
        info = json.loads(line)
        if "error" in info:
            raise RuntimeError(info["error"])
        return info

    def launch(self, *args, stdout=None):
        client = subprocess.Popen(args, env=self.env, stdin=subprocess.DEVNULL, stdout=stdout)
        self._clients.append(client)
        return client

    def stats(self):
        info = self._request(b"s")
        del info["bytes"]
        return info

    def wait_mapped(self, timeout=5.0):
        deadline = time.monotonic() + timeout
        while not self.stats()["mapped"]:
            if self._clients and all(p.poll() is not None for p in self._clients):
                raise RuntimeError("Clients exited before mapping a surface")
            if time.monotonic() >= deadline:
                raise TimeoutError("No Wayland surface mapped")
            time.sleep(.005)

    def step(self, timeout=.1):
        """One callback batch. Wait at most timeout seconds for a buffer commit."""
        ms = math.ceil(timeout * 1000)
        if timeout < 0 or ms > 2**31 - 1:
            raise ValueError("Invalid frame timeout")
        return self._request(struct.pack("=cI", b"p", ms))["updated"]

    def capture(self):
        """Composite current buffers without advancing animations."""
        info = self._request(b"c")
        size = info["bytes"]
        if not size:
            if self._png is None:
                raise RuntimeError("Unexpected empty capture")
            return self._png
        png = self._server.stdout.read(size)
        if len(png) != size:
            raise EOFError("Incomplete PNG")
        self._png = png
        return png

    def observe(self, timeout=.1):
        """Return (PNG, any_new_buffer). Freshness is display-wide."""
        updated = self.step(timeout)
        return self.capture(), updated

    def close(self):
        for proc in [*reversed(self._clients), self._server]:
            if proc is None:
                continue
            if proc.poll() is None:
                if proc is self._server:
                    proc.stdin.close()
                else:
                    proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if proc is self._server:
                proc.stdin.close()
                proc.stdout.close()
        self._server = None
        self._runtime.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def main():
    parser = argparse.ArgumentParser(description="Run a Wayland client on a private display.")
    parser.add_argument("--stdio", action="store_true",
                        help="Read observe lines on stdin and emit one JSON response per line")
    parser.add_argument("--no-pacing", action="store_true", help="Leave client EGL and Mesa settings unchanged")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--interval", type=float, default=1.0, help="Idle seconds between requests")
    parser.add_argument("--output", type=Path, default=Path("frames"))
    parser.add_argument("client", nargs="+", help="Use -- before the application command")
    args = parser.parse_args()
    if args.frames < 1 or args.interval < 0:
        parser.error("Use positive frame count and nonnegative interval")
    if args.stdio:
        with Display(args.width, args.height, pacing=not args.no_pacing) as display:
            display.launch(*args.client, stdout=sys.stderr)
            display.wait_mapped()
            for request in sys.stdin:
                if request.strip() != "observe":
                    print(json.dumps({"error": "Expected observe"}), flush=True)
                    continue
                png, updated = display.observe()
                print(json.dumps({"png": base64.b64encode(png).decode("ascii"),
                                  "updated": updated}), flush=True)
        return
    args.output.mkdir(exist_ok=True, parents=True)
    with Display(args.width, args.height, pacing=not args.no_pacing) as display:
        display.launch(*args.client)
        display.wait_mapped()
        for i in range(args.frames):
            if i:
                time.sleep(args.interval)
            png, updated = display.observe()
            path = args.output / f"{i+1:04}.png"
            path.write_bytes(png)
            print(json.dumps(dict(display.stats(), updated=updated, path=str(path))))


if __name__ == "__main__":
    main()
