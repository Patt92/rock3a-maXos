#!/usr/bin/env python3
"""Recover a bare Mach-O kernel by clearing appended prelink metadata only."""
import argparse
import hashlib
import struct
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("input", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
data = args.input.read_bytes()
assert data[:4] == bytes.fromhex("cffaedfe"), "Expected a thin x86-64 Mach-O"
assert struct.unpack_from("<I", data, 4)[0] == 0x01000007
count, command_bytes = struct.unpack_from("<II", data, 16)
assert 32 + command_bytes <= len(data)
prelink_names = {b"__PRELINK_TEXT", b"__PRELINK_INFO", b"__BUILTIN"}
core_end = 0
cleared = []
offset = 32
for _ in range(count):
    command, size = struct.unpack_from("<II", data, offset)
    assert size >= 8 and offset + size <= 32 + command_bytes
    if command == 0x19:
        assert size >= 72
        name = data[offset + 8:offset + 24].rstrip(b"\0")
        address, vm_size, file_offset, file_size = struct.unpack_from("<QQQQ", data, offset + 24)
        sections = struct.unpack_from("<I", data, offset + 64)[0]
        assert 72 + sections * 80 <= size
        assert file_offset + file_size <= len(data)
        if name in prelink_names:
            cleared.append((offset, sections, file_offset, file_size, name))
        else:
            core_end = max(core_end, file_offset + file_size)
    offset += size
assert offset == 32 + command_bytes
assert len(cleared) == 3, "Expected all three ravynOS prelink segments"
assert all(file_offset >= core_end for _, _, file_offset, file_size, _ in cleared if file_size)
output = bytearray(data[:core_end])
allowed = set()
for offset, sections, _, _, name in cleared:
    struct.pack_into("<QQQQ", output, offset + 24, 0, 0, 0, 0)
    allowed.update(range(offset + 24, offset + 56))
    for section in range(sections):
        start = offset + 72 + section * 80
        struct.pack_into("<QQI", output, start + 32, 0, 0, 0)
        allowed.update(range(start + 32, start + 52))
    print("Cleared metadata:", name.decode())
# No executable bytes, symbols, relocations, or other load commands may change.
assert all(before == after or index in allowed
           for index, (before, after) in enumerate(zip(data[:core_end], output)))
with args.output.open("xb") as destination:
    destination.write(output)
print("Kernel core bytes:", core_end)
print("SHA256:", hashlib.sha256(output).hexdigest())
