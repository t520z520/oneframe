"""Consume complete raw RFB updates like a continuously connected viewer."""

import socket
import struct
import sys

with socket.socket(socket.AF_UNIX) as sock:
    sock.connect(sys.argv[1])
    sock.settimeout(10)
    read = sock.makefile("rb").read
    assert read(12) == b"RFB 003.008\n"
    sock.sendall(b"RFB 003.008\n")
    assert 1 in read(read(1)[0])
    sock.sendall(b"\x01")
    assert read(4) == bytes(4)
    sock.sendall(b"\x01")
    w, h = struct.unpack(">HH", read(4))
    bpp = read(16)[0] // 8
    read(int.from_bytes(read(4), "big"))
    sock.sendall(struct.pack(">BBHi", 2, 0, 1, 0))
    n = 0
    while True:
        sock.sendall(struct.pack(">BBHHHH", 3, int(n > 0), 0, 0, w, h))
        assert read(2) == bytes(2)
        for _ in range(int.from_bytes(read(2), "big")):
            x, y, width, height, encoding = struct.unpack(">HHHHi", read(12))
            assert encoding == 0
            assert len(read(width * height * bpp)) == width * height * bpp
        n += 1
        print(n, flush=True)
