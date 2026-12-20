#!/usr/bin/env python3
"""Capture raw bytes from a VMware COM1 named pipe on Windows."""
import argparse
import ctypes
import msvcrt
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--pipe-name", required=True)
parser.add_argument("--log", required=True, type=Path)
parser.add_argument("--duration", type=float, default=90)
parser.add_argument("--connect-timeout", type=float, default=30)
args = parser.parse_args()
args.pipe = chr(92) * 2 + "." + chr(92) + "pipe" + chr(92) + args.pipe_name

end = time.monotonic() + args.connect_timeout
while True:
    try:
        stream = open(args.pipe, "r+b", buffering=0)
        break
    except OSError:
        if time.monotonic() >= end:
            raise
        time.sleep(0.2)

handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
peek = ctypes.windll.kernel32.PeekNamedPipe
peek.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
                 ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p]
peek.restype = ctypes.c_int
args.log.parent.mkdir(parents=True, exist_ok=True)
received = 0
deadline = time.monotonic() + args.duration
with stream, args.log.open("ab") as log:
    while time.monotonic() < deadline:
        available = ctypes.c_ulong()
        if not peek(handle, None, 0, None, ctypes.byref(available), None):
            raise ctypes.WinError()
        if available.value:
            block = stream.read(min(available.value, 65536))
            log.write(block)
            log.flush()
            received += len(block)
        else:
            time.sleep(0.02)
print(f"captured={received} log={args.log}", flush=True)
