"""Publish an existing One Frame display to a host's viewer."""

import os
import secrets
import select
import socket
import subprocess
import sys
import threading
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


def _relay(peer, server):
    while True:
        ready, _, _ = select.select([peer, server], [], [])
        for src in ready:
            buf = src.recv(65536)
            if not buf:
                return
            (server if src is peer else peer).sendall(buf)


def native_takeover(listener, cmd, env):
    """Tie a takeover lease to the peer, including an aborted RFB handshake.

    WayVNC -e may stay alive when a client disconnects before authentication.
    Give this process exactly one pending connection and unlink its listener
    before launch. The public socket stays with the launcher for the next user.
    """
    with ExitStack() as stack:
        peer = stack.enter_context(listener.accept()[0])
        server = stack.enter_context(socket.socket(socket.AF_UNIX))
        with socket.socket(socket.AF_UNIX) as backend:
            path = Path(env["XDG_RUNTIME_DIR"]) / "takeover.rfb"
            backend.bind(str(path))
            try:
                backend.listen(1)
                server.connect(str(path))
            finally:
                path.unlink()
            fd = backend.fileno()
            child = subprocess.Popen(
                [*cmd, str(fd)],
                pass_fds=(fd,),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=sys.stderr,
            )

        def forward():
            with peer, server:
                try:
                    peer.settimeout(8)
                    server.settimeout(8)
                    _relay(peer, server)
                except OSError:
                    pass
                finally:
                    child.terminate()

        try:
            threading.Thread(target=forward, daemon=True).start()
        except BaseException:
            child.kill()
            child.wait()
            raise
        stack.pop_all()  # The relay now owns both connections.
        return child


def vnc_password_only(peer, path):
    """OpenClaw prefers Apple Remote Desktop if both ARD and VncAuth are offered.
    Keep the challenge, response and authentication result end-to-end.
    """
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
            _relay(peer, server)
        except OSError:
            return


@contextmanager
def bridge(listener, path):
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
