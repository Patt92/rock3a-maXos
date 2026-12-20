import struct, subprocess
from pathlib import Path

# Load symbols from kernel
candidate = '/mnt/build/ravynOS/arm64/build/recovery-apfs-01/kernel-recovery-apfs.candidate'
nm_raw = subprocess.check_output(['llvm-nm', '-n', candidate], text=True)
syms = {}
for l in nm_raw.splitlines():
    p = l.strip().split()
    if len(p) >= 3:
        syms[int(p[0], 16)] = p[2]

data = Path(candidate).read_bytes()
ztv_ioservice = [a for a, n in syms.items() if n == '__ZTV9IOService'][0]
file_off = ztv_ioservice - 0xfffffff007004000
vtable_host = data[file_off + 16 : file_off + 16 + 0x300]

host_slots = []
for idx in range(0, len(vtable_host), 8):
    ptr = struct.unpack_from('<Q', vtable_host, idx)[0]
    name = syms.get(ptr, hex(ptr))
    host_slots.append((idx, name))

# Load Big Sur fixups for AppleAPFSContainerScheme
asm_lines = Path('/mnt/build/ravynOS/arm64/build/recovery-apfs-01/apfs-kernel.S').read_text().splitlines()
bs_fixups = {}
for l in asm_lines:
    if l.startswith('.quad _rvn_apfs_3bc7'):
        p = [x.strip() for x in l.split(',')]
        bs_fixups[p[0].split()[1]] = p[1]

base = 0x3bc7168
bs_slots = []
for off in range(0, 0x400, 8):
    s = f'_rvn_apfs_{base + off:x}'
    bs_slots.append((off, s, bs_fixups.get(s, 'NONE')))

print("=== VTABLE COMPARISON: Host IOService vs Big Sur AppleAPFSContainerScheme ===")
for h_off, h_name in host_slots[:50]:
    bs_off, bs_slot, bs_name = bs_slots[h_off // 8]
    print(f"Host +{hex(h_off):<6} {h_name:<45} | BS +{hex(bs_off):<6} {bs_name}")
