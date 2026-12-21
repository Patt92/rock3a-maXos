#!/usr/bin/env python3
"""Convert a WindowServer framebuffer dump from the ROCK 3A Metal plug-in to PNG.

The plug-in (malum-metal/rock3a/cpu/mfcpu_pass.c maybe_screenshot) writes /private/tmp/malum-shot.raw
after `touch /private/tmp/malum_shot`: "MFSHOT01", width, height, pitch, MTLPixelFormat (u32 LE each),
then the rows. Formats: 80 BGRA8Unorm, 81 BGRA8Unorm_sRGB, 70/71 RGBA8, 115 RGBA16Float (values already
sRGB-encoded, clamped to [0, 1] as the kernel's present path does).

usage: rock3a-shot-to-png.py SHOT.raw OUT.png [--scale N]
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path


def rows_rgb(data, width, height, pitch, fmt):
    for y in range(height):
        row = data[y * pitch: y * pitch + width * (8 if fmt == 115 else 4)]
        out = bytearray(width * 3)
        if fmt in (80, 81):
            out[0::3], out[1::3], out[2::3] = row[2::4], row[1::4], row[0::4]
        elif fmt in (70, 71):
            out[0::3], out[1::3], out[2::3] = row[0::4], row[1::4], row[2::4]
        elif fmt == 115:
            vals = struct.unpack(f'<{width * 4}e', row)
            for x in range(width):
                for c in range(3):
                    v = vals[x * 4 + c]
                    v = 0.0 if v != v or v < 0 else (1.0 if v > 1 else v)
                    out[x * 3 + c] = int(v * 255 + 0.5)
        else:
            raise SystemExit(f'pixel format {fmt} not supported')
        yield bytes(out)


def write_png(path, width, height, rows):
    raw = b''.join(b'\0' + r for r in rows)

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)

    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')
    Path(path).write_bytes(png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('raw')
    ap.add_argument('png')
    ap.add_argument('--scale', type=int, default=1, help='keep every Nth pixel (smaller image)')
    a = ap.parse_args()
    data = Path(a.raw).read_bytes()
    if data[:8] != b'MFSHOT01':
        raise SystemExit('not a MFSHOT01 dump')
    width, height, pitch, fmt = struct.unpack_from('<4I', data, 8)
    body = data[24:]
    if len(body) < pitch * height:
        raise SystemExit(f'dump too short: {len(body)} < {pitch * height}')
    rows = list(rows_rgb(body, width, height, pitch, fmt))
    s = max(1, a.scale)
    if s > 1:
        rows = [r[::1] for r in rows[::s]]
        rows = [b''.join(r[x * 3:x * 3 + 3] for x in range(0, width, s)) for r in rows]
        width, height = (width + s - 1) // s, len(rows)
    write_png(a.png, width, height, rows)
    print(f'{a.png}: {width}x{height} from format {fmt}')


if __name__ == '__main__':
    sys.exit(main())
