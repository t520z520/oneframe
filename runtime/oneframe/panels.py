"""Publish an existing One Frame display to a host's viewer."""

import fcntl
import os
import secrets
import socket
from contextlib import ExitStack, contextmanager
from pathlib import Path


def private(path, data, stack):
    with path.open("x", encoding="utf-8") as file:
        os.fchmod(file.fileno(), 0o600)
        stack.callback(path.unlink, missing_ok=True)
        file.write(data)


def openclaw(stack, env, root, port):
    # The gateway probes and authenticates before it opens the viewer connection.
    listener = stack.enter_context(socket.socket())
    listener.bind(("127.0.0.1", port))
    listener.listen(8)
    password = root / "vnc-password"
    private(password, secrets.token_urlsafe(6) + "\n", stack)
    env.update(
        ONEFRAME_VNC_PORT=str(listener.getsockname()[1]),
        ONEFRAME_VNC_PASSWORD_FILE=str(password),
    )
    if not env.get("DISPLAY"):
        private(
            root / "wayvnc.conf",
            "enable_auth=true\nrelax_encryption=true\nallow_broken_crypto=true\npassword="
            + password.read_text(),
            stack,
        )
    return listener


def start_time():
    # Match the Linux psutil.Process.create_time used by Hermes for PID reuse.
    boot = next(
        row
        for row in Path("/proc/stat").read_text().splitlines()
        if row.startswith("btime ")
    )
    ticks = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19]
    return int(boot.split()[1]) + int(ticks) / os.sysconf("SC_CLK_TCK")


@contextmanager
def publish_hermes(env, listener):
    profile = Path(env["HERMES_HOME"])
    if not profile.is_absolute():
        raise ValueError("Set HERMES_HOME to an absolute profile directory")
    state = profile / "bot-desktop"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        state.is_symlink()
        or state.stat().st_uid != os.getuid()
        or state.stat().st_mode & 0o077
    ):
        raise PermissionError("Hermes bot-desktop must be private (0700)")
    with ExitStack() as cleanup:
        with (state / "start.lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            keys = (
                "DISPLAY",
                "WAYLAND_DISPLAY",
                "CUA_DRIVER_RS_ENABLE_WAYLAND",
                "ONEFRAME_PANEL",
                "XAUTHORITY",
                "XDG_RUNTIME_DIR",
                "DBUS_SESSION_BUS_ADDRESS",
                "XDG_SESSION_TYPE",
                "GDK_BACKEND",
                "QT_QPA_PLATFORM",
                "ONEFRAME_CONTROL",
                "ONEFRAME_DISPLAY",
            )
            lines = [f"{k}={env[k]}" for k in keys if k in env]
            if any("\n" in line or "\r" in line for line in lines):
                raise ValueError("Invalid desktop environment")
            private(state / "env", "\n".join(lines) + "\n", cleanup)
            sock = state / "rfb.sock"
            sock.symlink_to(listener.getsockname())
            cleanup.callback(sock.unlink, missing_ok=True)
            private(state / "launcher.pid", f"{os.getpid()} {start_time()}\n", cleanup)
        yield


def vnc_password_only(peer, path):
    """OpenClaw prefers Apple Remote Desktop if both ARD and VncAuth are offered.
    Keep the challenge, response and authentication result end-to-end.
    """
    import select

    with peer, socket.socket(socket.AF_UNIX) as server:
        try:
            server.settimeout(8)
            peer.settimeout(8)
            server.connect(path)
            version = b"RFB 003.008\n"
            if server.recv(12, socket.MSG_WAITALL) != version:
                return
            peer.sendall(version)
            if peer.recv(12, socket.MSG_WAITALL) != version:
                return
            server.sendall(version)
            size = server.recv(1)
            if not size or 2 not in server.recv(size[0], socket.MSG_WAITALL):
                return
            peer.sendall(b"\x01\x02")
            if peer.recv(1) != b"\x02":
                return
            server.sendall(b"\x02")
            while True:
                ready, _, _ = select.select([peer, server], [], [])
                for src in ready:
                    buf = src.recv(65536)
                    if not buf:
                        return
                    (server if src is peer else peer).sendall(buf)
        except OSError:
            return


@contextmanager
def bridge(listener, path):
    import threading

    slots = threading.BoundedSemaphore(8)
    stopped = threading.Event()

    def handle(peer):
        try:
            vnc_password_only(peer, path)
        finally:
            slots.release()

    def accept():
        while not stopped.is_set():
            try:
                peer, _ = listener.accept()
            except OSError:
                return
            if slots.acquire(False):
                threading.Thread(target=handle, args=(peer,), daemon=True).start()
            else:
                peer.close()

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        listener.shutdown(socket.SHUT_RDWR)
        thread.join(timeout=1)
