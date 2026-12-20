#!/usr/bin/env python3
"""Capture a local VMware VNC framebuffer using the RFB 3.x raw encoding."""
import argparse
import socket
import struct
from pathlib import Path

def recv_exact(sock, count):
    chunks = bytearray()
    while len(chunks) < count:
        part = sock.recv(count - len(chunks))
        if not part:
            raise EOFError("VNC server closed the connection")
        chunks.extend(part)
    return bytes(chunks)

def save_bmp(path, width, height, rgbx):
    row_bytes = width * 3
    pad = (-row_bytes) % 4
    pixels = bytearray()
    for y in range(height - 1, -1, -1):
        row = rgbx[y * width * 4:(y + 1) * width * 4]
        for x in range(width):
            b, g, r = row[x * 4:x * 4 + 3]
            pixels.extend((b, g, r))
        pixels.extend(b"\0" * pad)
    offset = 14 + 40
    size = offset + len(pixels)
    header = struct.pack("<2sIHHI", b"BM", size, 0, 0, offset)
    dib = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    Path(path).write_bytes(header + dib + pixels)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5943)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with socket.create_connection((args.host, args.port), timeout=8) as s:
        s.settimeout(15)
        server_version = recv_exact(s, 12)
        print("server_version=" + repr(server_version))
        if not server_version.startswith(b"RFB "):
            raise RuntimeError("unexpected RFB greeting")
        minor = int(server_version[8:11])
        s.sendall(b"RFB 003.%03d\n" % min(minor, 8))
        if minor >= 7:
            n = recv_exact(s, 1)[0]
            if n == 0:
                ln = struct.unpack(">I", recv_exact(s, 4))[0]
                raise RuntimeError("VNC refused: " + recv_exact(s, ln).decode("utf-8", "replace"))
            sec = recv_exact(s, n)
            print("security_types=" + repr(list(sec)))
            if 1 not in sec:
                raise RuntimeError("VNC server does not offer unauthenticated access")
            s.sendall(b"\x01")
            result = struct.unpack(">I", recv_exact(s, 4))[0]
            if result:
                raise RuntimeError("VNC None-auth failed: " + str(result))
        else:
            sec = struct.unpack(">I", recv_exact(s, 4))[0]
            if sec != 1:
                raise RuntimeError("unsupported VNC security type: " + str(sec))
        s.sendall(b"\x01")
        init = recv_exact(s, 24)
        width, height = struct.unpack(">HH", init[:4])
        pixfmt = init[4:20]
        name_len = struct.unpack(">I", init[20:24])[0]
        name = recv_exact(s, name_len)
        print("framebuffer={0}x{1} pixel_format={2} name={3}".format(width, height, list(pixfmt), name.decode("utf-8", "replace")))
        # Request 32-bit little-endian RGB and Raw rectangles only.
        pf = struct.pack(">BBBBHHHBBB3x", 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
        s.sendall(b"\x00\x00\x00\x00" + pf)
        s.sendall(struct.pack(">BBHi", 2, 0, 1, 0))
        s.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, width, height))
        framebuffer = bytearray(width * height * 4)
        updated = False
        while not updated:
            msg = recv_exact(s, 1)[0]
            if msg == 0:
                _pad = recv_exact(s, 1)
                nrects = struct.unpack(">H", recv_exact(s, 2))[0]
                for _ in range(nrects):
                    x, y, w, h, enc = struct.unpack(">HHHHi", recv_exact(s, 12))
                    if enc != 0:
                        raise RuntimeError("unsupported rectangle encoding: " + str(enc))
                    data = recv_exact(s, w * h * 4)
                    for row in range(h):
                        dst = ((y + row) * width + x) * 4
                        src = row * w * 4
                        framebuffer[dst:dst + w * 4] = data[src:src + w * 4]
                updated = True
            elif msg == 2:
                continue
            elif msg == 3:
                _header = recv_exact(s, 7)
                length = struct.unpack(">I", recv_exact(s, 4))[0]
                recv_exact(s, length)
            else:
                raise RuntimeError("unsupported server message type: " + str(msg))
        save_bmp(args.out, width, height, framebuffer)
        print("saved=" + args.out)
if __name__ == "__main__":
    main()
