#!/usr/bin/env python3
"""Build a U-Boot legacy script image (`boot.scr`) the way `mkimage -A arm64 -O linux -T script
-C none` does, without needing the U-Boot tools installed.

Header layout: U-Boot include/image.h (struct legacy_img_hdr), all fields big-endian, 64 bytes.
The header CRC covers the header with the hcrc field zeroed; the data CRC covers the table and script.
U-Boot tools/mkimage.c and boot/image-board.c encode IH_TYPE_SCRIPT as a multi-image:
one big-endian script length, a zero terminator, then the script text.

Usage: boot_scr.py INPUT.cmd OUTPUT.scr
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

IH_MAGIC = 0x27051956
IH_OS_LINUX = 5
IH_ARCH_ARM64 = 22
IH_TYPE_SCRIPT = 6
IH_COMP_NONE = 0
HEADER_SIZE = 64
TABLE_SIZE = 8
MAX_SCRIPT = (64 << 10) - HEADER_SIZE - TABLE_SIZE  # bootmeth_script.c reads at most 64 KiB


def build(script: bytes, name: str = "boot.scr", timestamp: int = 0) -> bytes:
    if not script or len(script) > MAX_SCRIPT:
        raise ValueError(f"script size must be 1..{MAX_SCRIPT} bytes")
    if b"\0" in script:
        raise ValueError("script contains NUL bytes")
    if not (0 <= timestamp <= 0xFFFFFFFF):
        raise ValueError("timestamp does not fit the header field")
    data = struct.pack(">II", len(script), 0) + script
    header = struct.pack(
        ">7I4B32s",
        IH_MAGIC,
        0,  # header CRC placeholder
        timestamp,
        len(data),
        0,  # load address unused for scripts
        0,  # entry point unused for scripts
        zlib.crc32(data) & 0xFFFFFFFF,
        IH_OS_LINUX,
        IH_ARCH_ARM64,
        IH_TYPE_SCRIPT,
        IH_COMP_NONE,
        name.encode("ascii").ljust(32, b"\0")[:32],
    )
    hcrc = zlib.crc32(header) & 0xFFFFFFFF
    return header[:4] + struct.pack(">I", hcrc) + header[8:] + data


def verify(blob: bytes) -> dict[str, int | str]:
    """Parse and check a legacy script image; raises ValueError on any mismatch."""
    if len(blob) < HEADER_SIZE:
        raise ValueError("image shorter than its header")
    magic, hcrc, timestamp, size, load, entry, dcrc, os_, arch, kind, comp, name = struct.unpack(
        ">7I4B32s", blob[:HEADER_SIZE]
    )
    if magic != IH_MAGIC:
        raise ValueError(f"bad magic {magic:#010x}")
    zeroed = blob[:4] + b"\0\0\0\0" + blob[8:HEADER_SIZE]
    if zlib.crc32(zeroed) & 0xFFFFFFFF != hcrc:
        raise ValueError("header CRC mismatch")
    if os_ != IH_OS_LINUX or arch != IH_ARCH_ARM64 or kind != IH_TYPE_SCRIPT or comp != IH_COMP_NONE:
        raise ValueError(f"unexpected os/arch/type/comp {os_}/{arch}/{kind}/{comp}")
    data = blob[HEADER_SIZE:]
    if len(data) != size:
        raise ValueError(f"data is {len(data)} bytes, header says {size}")
    if zlib.crc32(data) & 0xFFFFFFFF != dcrc:
        raise ValueError("data CRC mismatch")
    if not TABLE_SIZE < size <= MAX_SCRIPT + TABLE_SIZE:
        raise ValueError("missing or oversized legacy script")
    length, terminator = struct.unpack_from(">II", data)
    if terminator or length != size - TABLE_SIZE or b"\0" in data[TABLE_SIZE:]:
        raise ValueError("invalid U-Boot script component table or content")
    return {"timestamp": timestamp, "size": length, "load": load, "entry": entry,
            "name": name.split(b"\0")[0].decode("ascii")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build a U-Boot legacy script image (boot.scr)")
    ap.add_argument("script", type=Path, help="U-Boot script text, e.g. config/rock3a-boot.cmd")
    ap.add_argument("out", type=Path, help="output .scr/.img, e.g. build/rock3a-boot/boot.scr")
    args = ap.parse_args(argv)
    blob = build(args.script.read_bytes(), args.out.name)
    info = verify(blob)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(blob)
    print(f"{args.out}: {len(blob)} bytes (header {HEADER_SIZE} + table {TABLE_SIZE} + script {info['size']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
