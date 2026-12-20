import argparse
import ctypes
import msvcrt
import time

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipe-name", required=True)
    ap.add_argument("--text", required=True)
    ap.add_argument("--wait", type=float, default=2.0)
    args = ap.parse_args()
    pipe = chr(92) * 2 + "." + chr(92) + "pipe" + chr(92) + args.pipe_name
    stream = open(pipe, "r+b", buffering=0)
    stream.write(args.text.encode("ascii") + b"\r")
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    peek = ctypes.windll.kernel32.PeekNamedPipe
    peek.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p]
    peek.restype = ctypes.c_int
    deadline = time.monotonic() + args.wait
    data = bytearray()
    while time.monotonic() < deadline:
        available = ctypes.c_ulong()
        if not peek(handle, None, 0, None, ctypes.byref(available), None):
            raise ctypes.WinError()
        if available.value:
            data.extend(stream.read(min(available.value, 65536)))
        else:
            time.sleep(0.025)
    stream.close()
    print(data.decode("utf-8", "replace"))

if __name__ == "__main__":
    main()
