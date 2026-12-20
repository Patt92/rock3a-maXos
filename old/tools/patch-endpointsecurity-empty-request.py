#!/usr/bin/env python3
"""Create a test-only Catalina EndpointSecurity KEXT with exact-empty Monterey request support.

The original bundle is never modified. Only one verified 38-byte Mach-O region is replaced.
The output is unsigned research input; it accepts only the canonical empty 16-byte Monterey
packet and leaves every other invalid packet on Catalina's original error path.
"""
from pathlib import Path
import argparse
import hashlib
import shutil

EXPECTED_SOURCE = "4b5b7bb238cab0515263edd57631256f407e6b41266e33163b0669c44c37acf3"
EXPECTED_PATCHED = "a1c89c1c5f52ae93eb85b2f83735a9d87dfc40f43d3871573c86311f141db2ce"
OFFSET = 0x26B47
PATCH = bytes.fromhex(
    "41 83 fd 10 75 4e 49 8b 4c 24 30 e3 47 48 b8 10 00 "
    "00 00 10 00 00 00 48 33 01 48 0b 41 08 75 34 45 31 ed "
    "eb d5 90"
)
BINARY_RELATIVE = Path("Contents/MacOS/EndpointSecurity")

parser = argparse.ArgumentParser()
parser.add_argument("--source-bundle", required=True, type=Path)
parser.add_argument("--output-bundle", required=True, type=Path)
args = parser.parse_args()
source = args.source_bundle.resolve()
output = args.output_bundle.resolve()
if source == output:
    raise SystemExit("source and output bundle must differ")
if output.exists():
    raise SystemExit(f"refusing to overwrite existing output: {output}")
source_binary = source / BINARY_RELATIVE
raw = source_binary.read_bytes()
source_hash = hashlib.sha256(raw).hexdigest()
if source_hash != EXPECTED_SOURCE:
    raise SystemExit(f"unexpected source hash: {source_hash}")
if len(PATCH) != 38 or OFFSET + len(PATCH) > len(raw):
    raise SystemExit("patch length or bounds check failed")
output.parent.mkdir(parents=True, exist_ok=True)
shutil.copytree(source, output, copy_function=shutil.copy2)
patched_binary = output / BINARY_RELATIVE
data = bytearray(raw)
data[OFFSET:OFFSET + len(PATCH)] = PATCH
patched_binary.write_bytes(data)
patched_hash = hashlib.sha256(patched_binary.read_bytes()).hexdigest()
if patched_hash != EXPECTED_PATCHED:
    raise SystemExit(f"unexpected patched hash: {patched_hash}")
print(f"source bundle: {source}")
print(f"source SHA-256: {source_hash}")
print(f"patched bundle: {output}")
print(f"patched executable SHA-256: {patched_hash}")
print(f"changed bytes: [0x{OFFSET:x}, 0x{OFFSET + len(PATCH):x}) ({len(PATCH)} bytes)")
print("policy: exact {16,16,0,0} request only; other invalid request shapes retain the original error path")