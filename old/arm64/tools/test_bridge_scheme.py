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
        bs_by_name[name] = (off, s)

print("Mapping Host slots to ContainerScheme slots:")
replacements = {}
for h_off, h_name in sorted(host_slots.items()):
    target_slot = f'_rvn_apfs_{base + h_off:x}'
    current_dest = bs_fixups.get(target_slot, 'NONE')
    
    # Find matching BS method
    matched_dest = None
    if h_name in bs_by_name:
        matched_dest = h_name
    else:
        # Check override
        for prefix in ('AppleAPFSContainerScheme', 'IOStorage', 'IOPartitionScheme'):
            candidate_name = h_name.replace('IOService', prefix).replace('IORegistryEntry', prefix).replace('OSObject', prefix)
            if candidate_name in bs_by_name:
                matched_dest = candidate_name
                break
    
    if matched_dest and matched_dest != current_dest:
        replacements[target_slot] = (current_dest, matched_dest)
        print(f"Slot {target_slot} (Host +{hex(h_off)}): replace {current_dest} -> {matched_dest}")

print(f"Total slots to bridge in AppleAPFSContainerScheme: {len(replacements)}")
