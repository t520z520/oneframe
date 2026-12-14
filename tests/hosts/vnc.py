"""Receive a framebuffer over the private RFB socket and check lease exclusion."""
import os
import socket
import subprocess
import sys
import struct
import time


def connect(name):
    sock = socket.socket(socket.AF_UNIX)
    sock.settimeout(8)
    sock.connect(os.environ[name])
    return sock


def lease():
    with connect("ONEFRAME_CONTROL") as c:
        c.sendall(b"a")
        return c.recv(1)


def recv(n):
    data = bytearray()
    while len(data) < n:
        chunk = viewer.recv(n - len(data))
        if not chunk:
            break
        data.extend(chunk)
    if len(data) != n:
        raise RuntimeError(f"Short RFB response ({len(data)}/{n})")
    return data


assert lease() == b"1"
preview = "--preview" in sys.argv
if not preview and not os.getenv("DISPLAY"):
    # WayVNC can outlive a peer that disconnects before RFB negotiation.
    with connect("ONEFRAME_VNC") as viewer:
        assert recv(12) == b"RFB 003.008\n"
        assert lease() == b"H"
    for _ in range(50):
        if lease() == b"1":
            break
        time.sleep(.05)
    else:
        raise RuntimeError("Interrupted handshake retained the takeover lease")
if "--form" in sys.argv:
    app = subprocess.Popen(["yad", "--entry", "--title=VNC-test"], stdout=subprocess.PIPE)
    time.sleep(.8)
    assert app.poll() is None
with connect("ONEFRAME_VNC") as viewer:
    assert recv(12) == b"RFB 003.008\n"
    viewer.sendall(b"RFB 003.008\n")
    assert 1 in recv(recv(1)[0])
    viewer.sendall(b"\x01")
    assert recv(4) == bytes(4)
    viewer.sendall(b"\x01")
    w, h = struct.unpack(">HH", recv(4))
    bpp = recv(16)[0] // 8
    name = recv(int.from_bytes(recv(4), "big"))
    assert lease() == (b"1" if preview else b"H")
    viewer.sendall(struct.pack(">BBHi", 2, 0, 1, 0))
    viewer.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, w, h))
    assert recv(2) == bytes(2)
    rectangles = int.from_bytes(recv(2), "big")
    count = 0
    for _ in range(rectangles):
        x, y, width, height, encoding = struct.unpack(">HHHHi", recv(12))
        assert encoding == 0
        count += len(recv(width * height * bpp))
    assert count == w * h * bpp
    print("RFB framebuffer", w, h, count)
    if "--form" in sys.argv:
        for key in [ord("v"), ord("n"), ord("c"), 0xff0d]:
            for pressed in (1, 0):
                viewer.sendall(struct.pack(">BBHI", 4, pressed, 0, key))
                time.sleep(.04)
        if preview:
            time.sleep(.25)
            assert app.poll() is None
            app.terminate()
            app.wait(timeout=3)
        else:
            assert app.communicate(timeout=4)[0].strip() == b"vnc"
            print("VNC form submission verified")
for _ in range(50):
    if lease() == b"1":
        break
    time.sleep(.05)
else:
    raise RuntimeError("Agent lease did not resume")
