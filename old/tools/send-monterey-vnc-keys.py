import argparse
import socket
import struct
import time

def exact(sock, n):
    out = bytearray()
    while len(out) < n:
        part = sock.recv(n - len(out))
        if not part:
            raise EOFError("VNC server disconnected")
        out.extend(part)
    return bytes(out)

def event(sock, keysym, down):
    sock.sendall(bytes((4, 1 if down else 0, 0, 0)) + struct.pack(">I", keysym))

def tap(sock, keysym):
    event(sock, keysym, True)
    event(sock, keysym, False)
    time.sleep(0.025)

def send_text(sock, value):
    for ch in value:
        if ch.isupper():
            event(sock, 0xffe1, True)
            event(sock, ord(ch.lower()), True)
            event(sock, ord(ch.lower()), False)
            event(sock, 0xffe1, False)
        else:
            tap(sock, ord(ch))
        time.sleep(0.015)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5946)
    ap.add_argument("--text", required=True)
    ap.add_argument("--enter", action="store_true")
    args = ap.parse_args()
    with socket.create_connection(("127.0.0.1", args.port), timeout=8) as s:
        s.settimeout(8)
        version = exact(s, 12)
        if not version.startswith(b"RFB "):
            raise RuntimeError("Unexpected RFB server greeting")
        minor = int(version[8:11])
        s.sendall(b"RFB 003.%03d\n" % min(minor, 8))
        if minor >= 7:
            n = exact(s, 1)[0]
            if n == 0:
                ln = struct.unpack(">I", exact(s, 4))[0]
                raise RuntimeError(exact(s, ln).decode("utf-8", "replace"))
            types = exact(s, n)
            if 1 not in types:
                raise RuntimeError("No VNC None-auth option")
            s.sendall(b"\x01")
            if struct.unpack(">I", exact(s, 4))[0] != 0:
                raise RuntimeError("VNC auth failed")
        else:
            if struct.unpack(">I", exact(s, 4))[0] != 1:
                raise RuntimeError("Unsupported VNC auth")
        s.sendall(b"\x01")
        init = exact(s, 24)
        name_len = struct.unpack(">I", init[20:24])[0]
        exact(s, name_len)
        send_text(s, args.text)
        if args.enter:
            tap(s, 0xff0d)
        time.sleep(0.15)
        print("sent", repr(args.text), "enter=" + str(args.enter))

if __name__ == "__main__":
    main()
