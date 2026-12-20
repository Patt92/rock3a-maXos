import sys
import bisect

kernel = sys.argv[1]
addrs_to_lookup = [int(a, 16) for a in sys.argv[2:]]

import subprocess
res = subprocess.run(["llvm-nm", "-n", kernel], capture_output=True, text=True, check=True)

syms = []
for line in res.stdout.splitlines():
    parts = line.strip().split()
    if len(parts) >= 3:
        try:
            addr = int(parts[0], 16)
            name = parts[2]
            syms.append((addr, name))
        except ValueError:
            pass

syms.sort()
addrs = [s[0] for s in syms]

for t in addrs_to_lookup:
    idx = bisect.bisect_right(addrs, t) - 1
    if idx >= 0:
        base_addr, name = syms[idx]
        offset = t - base_addr
        print(f"0x{t:x} -> {name} + 0x{offset:x} (base: 0x{base_addr:x})")
    else:
        print(f"0x{t:x} -> <not found>")
