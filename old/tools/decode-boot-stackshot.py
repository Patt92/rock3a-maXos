#!/usr/bin/env python3
"""Decode complete serial boot KCDATA with offset, length and FNV validation."""
import argparse
from pathlib import Path
import re

p = argparse.ArgumentParser()
p.add_argument('log', type=Path)
p.add_argument('output', type=Path)
a = p.parse_args()
text = a.log.read_text(errors='replace').replace('\r', '')
headers = list(re.finditer(r'RAVYN_KCDATA_BEGIN bytes=(\d+) fnv=([0-9a-f]{8})', text))
if not headers:
    raise SystemExit('No boot stackshot header; no output written')
h = headers[-1]
length, expected = int(h[1]), int(h[2], 16)
if not 0 < length <= 1024*1024:
    raise SystemExit('Invalid reported length')
end = text.find('RAVYN_KCDATA_END', h.end())
if end < 0:
    raise SystemExit('Capture is not complete; no output written')
chunks = {}
for match in re.finditer(r'RAVYN_KCDATA:([0-9a-f]{8}):([0-9a-f]+)', text[h.end():end]):
    offset = int(match[1], 16)
    block = bytes.fromhex(match[2])
    if offset % 48 or offset >= length or len(block) != min(48, length-offset):
        raise SystemExit('Invalid serial chunk')
    if offset in chunks and chunks[offset] != block:
        raise SystemExit('Conflicting serial chunk')
    chunks[offset] = block
missing = [i for i in range(0, length, 48) if i not in chunks]
if missing:
    raise SystemExit(f'Missing {len(missing)} chunks; no output written')
data = b''.join(chunks[i] for i in range(0, length, 48))
actual = 2166136261
for byte in data:
    actual = ((actual ^ byte)*16777619) & 0xffffffff
if len(data) != length or actual != expected:
    raise SystemExit('Length/integrity mismatch; no output written')
if a.output.exists() and a.output.read_bytes() != data:
    raise SystemExit('Refusing to overwrite a different capture')
a.output.write_bytes(data)
print(f'Verified {len(data)} bytes, FNV {actual:08x}: {a.output}')
