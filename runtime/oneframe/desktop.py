"""Run an agent host and its clients on a private One Frame display."""

import argparse
import errno
import json
import os
import secrets
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

from . import Display, panels
from .hermes import Panel


def authority(path):
    # The cookie is unique to this display and stored in its mode-0700 directory.
    fields = (b"", b"", b"MIT-MAGIC-COOKIE-1", secrets.token_bytes(16))
    path.write_bytes(
        b"\xff\xff" + b"".join(struct.pack(">H", len(v)) + v for v in fields)
    )
    path.chmod(0o600)


def x11(display, width, height):
    env = display.env.copy()
    root = Path(env["XDG_RUNTIME_DIR"])
    env["XAUTHORITY"] = str(root / "Xauthority")
    authority(Path(env["XAUTHORITY"]))
    command = [
        "Xwayland",
        "-noreset",  # A short readiness probe may disconnect before Openbox connects.
        "-geometry",
        f"{width}x{height}",
        "-nolisten",
        "tcp",
        "-auth",
        env["XAUTHORITY"],
        "-shm",
        "-displayfd",
    ]
    # WSLg can mount /tmp/.X11-unix read-only. Reserve a Linux abstract
    # Unix socket before spawning the X server, with cookie authentication.
    listener = socket.socket(socket.AF_UNIX)
    for _ in range(32):
        number = 1000 + secrets.randbelow(30000)
        if Path(f"/tmp/.X11-unix/X{number}").exists():
            continue
        try:
            listener.bind(f"\0/tmp/.X11-unix/X{number}")
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
        else:
            break
    else:
        listener.close()
        raise RuntimeError("No unused local X display")
    listener.listen()
    command[1:1] = [f":{number}", "-listenfd", str(listener.fileno())]
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, "rb") as reader:
        try:
            server = subprocess.Popen(
                [*command, str(write_fd)],
                env=env,
                pass_fds=(write_fd, listener.fileno()),
                stdin=subprocess.DEVNULL,
                stdout=sys.stderr,
            )
            display._clients.append(server)
        finally:
            os.close(write_fd)
            listener.close()
        if not select.select([reader], [], [], 10)[0]:
            raise TimeoutError("Xwayland startup timed out")
        if reader.readline().strip() != str(number).encode():
            raise RuntimeError("Xwayland failed to allocate a display")
    env.pop("WAYLAND_DISPLAY")
    env.update(
        DISPLAY=":" + str(number),
        XDG_SESSION_TYPE="x11",
        GDK_BACKEND="x11",
        QT_QPA_PLATFORM="xcb",
    )
    env.pop("CUA_DRIVER_RS_ENABLE_WAYLAND", None)
    display.wait_mapped()
    wm = subprocess.Popen(
        ["openbox", "--sm-disable"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=sys.stderr,
    )
    display._clients.append(wm)
    for _ in range(100):
        if wm.poll() is not None:
            raise RuntimeError("Openbox startup failed")
        if (
            subprocess.run(
                ["xdotool", "get_desktop"],
                check=False,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode
            == 0
        ):
            return env
        display.step(0.02)
        time.sleep(0.02)
    raise TimeoutError("No X11 window manager")


def listen(stack, path):
    listener = stack.enter_context(socket.socket(socket.AF_UNIX))
    listener.bind(str(path))
    listener.listen(8)
    return listener


def serve(display, host, env, control, vnc, takeover, panel=None, screen=None):
    """The control connection stays open for the duration of a CUA call."""
    viewer = None
    leases = set()
    clients = set()
    try:
        while host.poll() is None:
            if any(p.poll() is not None for p in [display._server, *display._clients]):
                raise RuntimeError("Private display closed")
            if viewer and viewer.poll() is not None:
                viewer = None
            clients = {c for c in clients if c.poll() is None}
            sockets = [control, *leases]
            if screen:
                screen.expire()
                sockets.append(screen.socket)
            if vnc and (not viewer or takeover or env.get("DISPLAY")):
                sockets.append(vnc)
            for sock in select.select(sockets, [], [], 0.1)[0]:
                if sock in leases:
                    # A second byte is not part of this single-call protocol.
                    leases.remove(sock)
                    sock.close()
                elif screen and sock is screen.socket:
                    screen.serve(bool(leases))
                elif sock is vnc:
                    if not env.get("DISPLAY"):
                        if takeover and (leases or viewer):
                            sock.accept()[0].close()
                            continue
                        # Inherit only the private Unix or loopback listener.
                        config = (
                            str(Path(env["XDG_RUNTIME_DIR"]) / "wayvnc.conf")
                            if panel == "openclaw"
                            else "/dev/null"
                        )
                        cmd = ["wayvnc", "-C", config, "-R", "-e", "-x"]
                        if takeover:
                            viewer = panels.native_takeover(sock, cmd, env)
                            continue
                        if not panel:
                            cmd.append("-d")
                        viewer = subprocess.Popen(
                            [*cmd, str(sock.fileno())],
                            pass_fds=(sock.fileno(),),
                            env=env,
                            stdin=subprocess.DEVNULL,
                            stdout=sys.stderr,
                        )
                        continue
                    with sock.accept()[0] as peer:
                        if viewer or (leases and takeover) or len(clients) >= 8:
                            continue
                        # inetd mode serves this one local connection only.
                        cmd = [
                            "x11vnc",
                            "-norc",
                            "-inetd",
                            "-once",
                            "-quiet",
                            "-noclipboard",
                            "-noipv6",
                            "-rfbport",
                            "0",
                        ]
                        if panel == "openclaw":
                            cmd.extend(
                                ["-passwdfile", env["ONEFRAME_VNC_PASSWORD_FILE"]]
                            )
                        if panel:
                            clients.add(
                                subprocess.Popen(cmd, stdin=peer, stdout=peer, env=env)
                            )
                            continue
                        if not takeover and not panel:
                            cmd.append("-viewonly")
                        viewer = subprocess.Popen(cmd, stdin=peer, stdout=peer, env=env)
                else:
                    conn = sock.accept()[0]
                    conn.settimeout(1)
                    try:
                        op = conn.recv(1)
                        if screen and screen.token:
                            conn.sendall(b"H")
                        elif screen and op == b"C" and leases:
                            screen.publish(conn)
                        elif op == b"m" and not (viewer and takeover):
                            data = conn.recv(20, socket.MSG_WAITALL)
                            if len(data) == 20:
                                command = struct.pack(
                                    "=c5i", op, *struct.unpack(">5i", data)
                                )
                                conn.sendall(
                                    json.dumps(display._request(command)).encode()
                                )
                        elif op == b"f" and not (viewer and takeover):
                            data = conn.recv(4, socket.MSG_WAITALL)
                            if len(data) == 4:
                                (serial,) = struct.unpack(">I", data)
                                conn.sendall(
                                    json.dumps(
                                        display._request(struct.pack("=cI", op, serial))
                                    ).encode()
                                )
                        elif op == b"i":
                            conn.sendall(json.dumps(display._request(b"i")).encode())
                        elif viewer and takeover:
                            conn.sendall(b"H")
                        elif op in (b"p", b"a"):
                            if op == b"p":
                                display.step(0.1)
                            conn.sendall(b"1")
                            leases.add(conn)
                    except (OSError, ValueError, struct.error):
                        pass
                    finally:
                        if conn not in leases:
                            conn.close()
        return host.returncode
    finally:
        for conn in leases:
            conn.close()
        for proc in (*clients, viewer, host):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def run(args):
    with ExitStack() as stack:
        display = stack.enter_context(
            Display(args.width, args.height, pacing=args.native and not args.no_pacing)
        )
        root = Path(display.env["XDG_RUNTIME_DIR"])
        if args.native:
            env = display.env.copy()
            env.pop("XAUTHORITY", None)
            env.update(
                GDK_BACKEND="wayland",
                QT_QPA_PLATFORM="wayland",
                NIXOS_OZONE_WL="1",
                WAYLAND_DISPLAY=str(root / env["WAYLAND_DISPLAY"]),
                CUA_DRIVER_RS_ENABLE_WAYLAND="1",
            )
        else:
            env = x11(display, args.width, args.height)
        # D-Bus starts before the private runtime directory exists. Update
        # service activation so simultaneous AT-SPI buses get distinct sockets.
        keys = [
            k
            for k in (
                "XDG_RUNTIME_DIR",
                "DISPLAY",
                "XAUTHORITY",
                "WAYLAND_DISPLAY",
                "MESA_VK_WSI_PRESENT_MODE",
                "ONEFRAME_FORCE_INTERVAL",
                "LD_PRELOAD",
                "LD_LIBRARY_PATH",
            )
            if k in env
        ]
        subprocess.run(
            ["dbus-update-activation-environment", *keys], env=env, check=True
        )
        control = listen(stack, root / "observe.sock")
        env.update(
            ONEFRAME_CONTROL=control.getsockname(),
            ONEFRAME_DISPLAY=env.get("DISPLAY") or env["WAYLAND_DISPLAY"],
        )
        for key in (
            "ONEFRAME_VNC",
            "ONEFRAME_VNC_PORT",
            "ONEFRAME_VNC_PASSWORD_FILE",
            "ONEFRAME_PANEL",
        ):
            env.pop(key, None)
        if args.panel:
            env["ONEFRAME_PANEL"] = args.panel
        vnc = None
        if args.panel == "openclaw":
            vnc = panels.openclaw(stack, env, root, args.panel_port)
            if args.native:
                backend = listen(stack, root / "openclaw.rfb")
                stack.enter_context(panels.bridge(vnc, backend.getsockname()))
                vnc = backend
        elif args.vnc:
            vnc = listen(stack, root / "desktop.rfb")
            env["ONEFRAME_VNC"] = vnc.getsockname()
            print(f"One Frame VNC socket {vnc.getsockname()}", file=sys.stderr)
        screen = (
            Panel(stack, display, env, args.width, args.height)
            if args.panel == "hermes"
            else None
        )
        host = subprocess.Popen(args.command, env=env)
        return serve(
            display, host, env, control, vnc, args.vnc == "takeover", args.panel, screen
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--native",
        action="store_true",
        help="Run Wayland clients directly without Xwayland",
    )
    parser.add_argument(
        "--no-pacing",
        action="store_true",
        help="Leave client EGL and Mesa settings unchanged",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--panel",
        choices=["openclaw", "hermes"],
        help="Publish the private display to the framework's desktop viewer",
    )
    parser.add_argument(
        "--panel-port",
        type=int,
        default=0,
        help="OpenClaw loopback port (default random)",
    )
    mode.add_argument(
        "--vnc",
        choices=["preview", "takeover"],
        help="Expose a private Unix RFB socket for one viewer",
    )
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.panel_port and (
        args.panel != "openclaw" or not 1 <= args.panel_port <= 65535
    ):
        parser.error("--panel-port requires --panel openclaw and a valid port")
    if args.panel == "hermes" and not args.native:
        parser.error("The Hermes One Frame panel requires --native")
    if args.panel == "hermes" and not os.getenv("HERMES_HOME"):
        parser.error("Set HERMES_HOME to the profile for the Hermes panel")
    if args.command[:1] == ["--"]:
        args.command.pop(0)
    if not args.command:
        parser.error("Pass -- followed by the host command")
    if __name__ != "__main__" or not os.environ.pop("_ONEFRAME_PRIVATE_BUS", None):
        env = dict(os.environ, _ONEFRAME_PRIVATE_BUS="1")
        for key in (
            "DBUS_SESSION_BUS_ADDRESS",
            "AT_SPI_BUS_ADDRESS",
            "DISPLAY",
            "WAYLAND_DISPLAY",
        ):
            env.pop(key, None)
        dbus = Path(shutil.which("dbus-run-session") or "dbus-run-session")
        config = dbus.parent.parent / "share/dbus-1/session.conf"
        flags = [f"--config-file={config}"] if config.exists() else []
        # A Nix entry point can have a private Python search path. Pass just
        # our package directory to the subprocess, never to the agent host.
        bootstrap = (
            "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
            "runpy.run_module('oneframe.desktop',run_name='__main__')"
        )
        os.execvpe(
            "dbus-run-session",
            [
                "dbus-run-session",
                *flags,
                "--",
                sys.executable,
                "-I",
                "-c",
                bootstrap,
                str(Path(__file__).resolve().parents[1]),
                *sys.argv[1:],
            ],
            env,
        )
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
