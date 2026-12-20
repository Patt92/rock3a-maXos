import struct, subprocess
from pathlib import Path

candidate = '/mnt/build/ravynOS/arm64/build/recovery-apfs-01/kernel-recovery-apfs.candidate'
nm_raw = subprocess.check_output(['llvm-nm', '-n', candidate], text=True)
syms = {int(p[0], 16): p[2] for p in (l.strip().split() for l in nm_raw.splitlines()) if len(p) >= 3}
data = Path(candidate).read_bytes()
ztv = [a for a, n in syms.items() if n == '__ZTV9IOService'][0]
file_off = ztv - 0xfffffff007004000
vtable_host = data[file_off + 16 : file_off + 16 + 1352]

host_slots = {}
for idx in range(0, len(vtable_host), 8):
    ptr = struct.unpack_from('<Q', vtable_host, idx)[0]
    name = syms.get(ptr, hex(ptr))
    host_slots[idx] = name

# Big Sur slots
asm_lines = Path('/mnt/build/ravynOS/arm64/build/recovery-apfs-01/apfs-kernel.S').read_text().splitlines()
bs_fixups = {}
for l in asm_lines:
    if l.startswith('.quad _rvn_apfs_3bc7'):
        p = [x.strip() for x in l.split(',')]
        bs_fixups[p[0].split()[1]] = p[1]

base = 0x3bc7168
bs_by_name = {}
for off in range(0, 2360, 8):
    s = f'_rvn_apfs_{base + off:x}'
    name = bs_fixups.get(s, '')
    if name and not 'RESERVED' in name:
        bs_by_name[name] = off

print(f"Total non-reserved Big Sur methods in ContainerScheme: {len(bs_by_name)}")
matches = 0
for h_off, h_name in sorted(host_slots.items()):
    # try direct match
    bs_off = bs_by_name.get(h_name)
    if bs_off is not None:
        matches += 1
        print(f"Match: Host +{hex(h_off)} <-> BS +{hex(bs_off)} : {h_name}")
    else:
        # Check if overridden by AppleAPFSContainerScheme
        cs_name = h_name.replace('IOService', 'AppleAPFSContainerScheme').replace('IORegistryEntry', 'AppleAPFSContainerScheme')
        bs_cs_off = bs_by_name.get(cs_name)
        if bs_cs_off is not None:
            matches += 1
            print(f"Override Match: Host +{hex(h_off)} <-> BS +{hex(bs_cs_off)} : {h_name} -> {cs_name}")
        else:
            print(f"NO MATCH: Host +{hex(h_off)} : {h_name}")

print(f"Total matched: {matches} / {len(host_slots)}")
