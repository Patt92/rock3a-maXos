#!/usr/bin/env python3
"""Symbolicate kernel panic addresses against a kernel candidate. Usage: symbolicate.py KERNEL ADDR..."""
import subprocess, sys, bisect
kern = sys.argv[1]
out = subprocess.check_output(["llvm-nm", "-n", kern]).decode().splitlines()
syms = []
for l in out:
    p = l.split()
    if len(p) >= 3 and p[1] not in ("U", "u"):
        try: syms.append((int(p[0], 16), p[2]))
        except ValueError: pass
addrs = [a for a, _ in syms]
names = [n for _, n in syms]
dem = subprocess.run(["llvm-cxxfilt"], input="\n".join(names), capture_output=True, text=True).stdout.splitlines()
for a in sys.argv[2:]:
    v = int(a, 16)
    i = bisect.bisect_right(addrs, v) - 1
    print(f"{a} -> {dem[i] if i >= 0 else '?'} +0x{v - addrs[i]:x}" if i >= 0 else f"{a} -> ?")
