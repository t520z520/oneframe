"""Private, profile-scoped viewer. All state belongs to the desktop event loop."""

import base64
import fcntl
import json
import os
import secrets
import socket
import struct
import subprocess
import time
from pathlib import Path

LEASE_SECONDS = 10
MAX_FRAME = 24 * 1024 * 1024
# XKB keysyms for non-printable browser KeyboardEvent.key values.
KEYS = {
    "Enter": 0xFF0D,
    "Escape": 0xFF1B,
    "Tab": 0xFF09,
    "Backspace": 0xFF08,
    "Delete": 0xFFFF,
    "ArrowLeft": 0xFF51,
    "ArrowRight": 0xFF53,
    "ArrowUp": 0xFF52,
    "ArrowDown": 0xFF54,
    "Home": 0xFF50,
    "End": 0xFF57,
    "PageUp": 0xFF55,
    "PageDown": 0xFF56,
}
MODS = {"shift": 1, "ctrl": 2, "alt": 4, "meta": 8}


def listen(stack, home):
    directory = Path(home) / "oneframe"
    if not directory.is_absolute():
        raise ValueError("Set HERMES_HOME to an absolute profile directory")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = directory.stat()
    if directory.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError("Hermes oneframe directory must be private (0700)")
    lock = stack.enter_context((directory / "session.lock").open("a+"))
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise RuntimeError("This profile already has a One Frame desktop") from exc
    path = directory / "panel.sock"
    if path.is_socket() and not path.is_symlink():
        path.unlink()  # stale listener left after an unclean exit
    sock = stack.enter_context(socket.socket(socket.AF_UNIX))
    sock.bind(str(path))
    stack.callback(path.unlink, missing_ok=True)
    sock.listen(8)
    return sock


class Panel:
    def __init__(self, stack, display, env, width, height):
        self.socket = listen(stack, env["HERMES_HOME"])
        self.display, self.env = display, env
        self.width, self.height = width, height
        self.session = secrets.token_hex(16)
        self.token = None
        self.expires = 0
        self.buttons = set()
        self.x = self.y = 0
        self.agent = None
        self.seen = 0
        self.serial = 0
        self.live = None
        self.last_live = 0

    def publish(self, conn):
        """Accept only the pixels already obtained by the provider."""
        with conn.makefile("rb") as source:
            (length,) = struct.unpack(">I", source.read(4))
            if length > MAX_FRAME:
                return
            data = source.read(length)
        if len(data) != length:
            return
        mime = (
            "image/png"
            if data.startswith(b"iVBOR")
            else "image/jpeg"
            if data.startswith(b"/9j/")
            else None
        )
        self.agent = f"data:{mime};base64," + data.decode("ascii") if mime else None
        self.serial += 1
        self.seen = time.time()
        conn.sendall(b"1")

    def pointer(self, button=0, value=0, axis=0):
        self.display._request(
            struct.pack("=c5i", b"m", self.x, self.y, button, value, axis)
        )

    def release(self):
        for button in self.buttons:
            self.pointer(button)
        self.buttons.clear()
        self.token = None
        self.live = self.agent = None
        self.last_live = self.seen = 0
        self.serial += 1

    def expire(self):
        if self.token and time.monotonic() >= self.expires:
            self.release()

    def input(self, event):
        kind = event["kind"]
        if kind == "key":
            key = event["key"]
            mods = event.get("mods", [])
            if not isinstance(key, str) or not isinstance(mods, list) or len(mods) > 4:
                raise ValueError
            flags = 0
            for mod in mods:
                flags |= MODS[mod]
            special = KEYS.get(key, 0)
            if not special and (len(key) != 1 or not key.isprintable()):
                raise ValueError
            stroke = struct.pack(
                "=cIII", b"k", 0 if special else ord(key), special, flags
            )
            if not self.display._request(stroke)["sent"]:
                if flags or special:
                    raise ValueError
                subprocess.run(
                    ["wtype", "-"],
                    env=self.env,
                    input=key.encode(),
                    timeout=1,
                    check=True,
                )
            return
        x, y = event["x"], event["y"]
        if (
            type(x) is not int
            or type(y) is not int
            or not (0 <= x < self.width and 0 <= y < self.height)
        ):
            raise ValueError
        self.x, self.y = x, y
        if kind == "move":
            self.pointer()
        elif kind == "wheel":
            delta = event["delta"]
            if type(delta) is not int or not 1 <= abs(delta) <= 8:
                raise ValueError
            self.pointer(0, delta, 1)
        elif kind in ("down", "up"):
            button = event["button"]
            if type(button) is not int or button not in (1, 2, 3):
                raise ValueError
            self.pointer(button, int(kind == "down"))
            (self.buttons.add if kind == "down" else self.buttons.discard)(button)
        else:
            raise ValueError

    def dispatch(self, req, busy):
        self.expire()
        op = req["op"]
        meta = {"session": self.session, "width": self.width, "height": self.height}
        if op == "agent":
            if self.token:
                return {"error": "A person has control"}
            return dict(
                meta,
                serial=self.serial,
                seen=self.seen,
                frame=(
                    None
                    if req.get("session") == self.session
                    and req.get("serial") == self.serial
                    else self.agent
                ),
            )
        if req.get("session") != self.session:
            return {"error": "Desktop changed. Return to Agent View."}
        if op == "take":
            if self.token or busy:
                return {"error": "Desktop busy. Try again after the current action."}
            self.token = secrets.token_urlsafe(32)
            self.expires = time.monotonic() + LEASE_SECONDS
            self.live = None
            return dict(meta, token=self.token)
        if op != "live" or self.token or req.get("token"):
            if not self.token or not secrets.compare_digest(
                self.token, req.get("token", "")
            ):
                return {"error": "Control unavailable or expired"}
            if op == "release":
                self.release()
                return meta
            if op == "input":
                self.input(req["event"])
                return meta
            if op != "live":
                raise ValueError
            self.expires = time.monotonic() + LEASE_SECONDS
        # Coalesce simultaneous preview readers. Nothing renders on a timer.
        if self.live is None or time.monotonic() - self.last_live > 0.075:
            png, _ = self.display.observe(timeout=0.04)
            self.live = "data:image/png;base64," + base64.b64encode(png).decode()
            self.last_live = time.monotonic()
        return dict(meta, frame=self.live)

    def serve(self, busy):
        with self.socket.accept()[0] as peer:
            peer.settimeout(1)
            try:
                payload = peer.makefile("rb").readline(4097)
                if len(payload) > 4096:
                    raise ValueError
                result = self.dispatch(json.loads(payload), busy)
            except (
                TypeError,
                KeyError,
                ValueError,
                OSError,
                subprocess.SubprocessError,
            ):
                result = {"error": "Invalid or unavailable desktop operation"}
            try:
                peer.sendall(json.dumps(result).encode())
            except OSError:
                pass
