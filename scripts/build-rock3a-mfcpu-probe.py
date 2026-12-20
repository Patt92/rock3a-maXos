#!/usr/bin/env python3
"""Build tests/metal/rock3a_mfcpu_probe.m (board probe for an uninstalled MalumRock3aMetal.bundle) with
the extracted macOS SDK in build/MacOSX.sdk. Output: build/rock3a-mfcpu-probe/rock3a-mfcpu-probe."""
import hashlib
import subprocess as sp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
out = ROOT/'build/rock3a-mfcpu-probe/rock3a-mfcpu-probe'
out.parent.mkdir(parents=True, exist_ok=True)
sp.run(['clang', '--target=arm64-apple-macos15.0', '-mcpu=cortex-a55', '-isysroot', ROOT/'build/MacOSX.sdk',
        '-fuse-ld=lld', '-O2', '-Wall', '-Wextra', '-Werror', '-fno-objc-arc', '-framework', 'Foundation',
        '-framework', 'Metal', '-framework', 'IOKit', ROOT/'tests/metal/rock3a_mfcpu_probe.m', '-o', out],
       check=True, timeout=120)
print(out, hashlib.sha256(out.read_bytes()).hexdigest())
