import struct, subprocess
from pathlib import Path

candidate = '/mnt/build/ravynOS/arm64/build/recovery-apfs-01/kernel-recovery-apfs.candidate'
nm_raw = subprocess.check_output(['llvm-nm', '-n', candidate], text=True)
syms = {int(p[0], 16): p[2] for p in (l.strip().split() for l in nm_raw.splitlines()) if len(p) >= 3}
data = Path(candidate).read_bytes()

# Extract Host IOService vtable
ztv_ioservice = [a for a, n in syms.items() if n == '__ZTV9IOService'][0]
file_off = ztv_ioservice - 0xfffffff007004000
vtable_host_ioservice = data[file_off + 16 : file_off + 16 + 1352]
host_ioservice_slots = {idx: syms.get(struct.unpack_from('<Q', vtable_host_ioservice, idx)[0], '') 
                        for idx in range(0, len(vtable_host_ioservice), 8)}

# Load apfs-kernel.S and find all __ZTV symbols
asm_lines = Path('/mnt/build/ravynOS/arm64/build/recovery-apfs-01/apfs-kernel.S').read_text().splitlines()
all_ztvs = {}
for i, l in enumerate(asm_lines):
    if l.startswith('.globl __ZTV') and not 'MetaClass' in l:
        cname = l.split()[1].replace('__ZTV', '')
        all_ztvs[cname] = i

# Collect all PAC fixup lines
fixup_dict = {}
for l in asm_lines:
    if l.startswith('.quad _rvn_apfs_') and ',' in l:
        p = [x.strip() for x in l.split(',')]
        slot = p[0].split()[1]
        dest = p[1]
        fixup_dict[slot] = dest

total_bridged = 0
for mangled, line_idx in all_ztvs.items():
    # Only process classes that have enough slots for IOService
    slots = []
    for j in range(line_idx + 2, min(line_idx + 1200, len(asm_lines))):
        l = asm_lines[j]
        if l.startswith('.globl') or l.startswith('.section'):
            break
        if l.startswith('_rvn_apfs_') and l.endswith(':'):
            slots.append(l[:-1])
    
    if len(slots) < 169:
        print(f"Skipping {mangled}: only {len(slots)} slots")
        continue

    # Class methods in Big Sur
    bs_methods = {}
    for off_idx, s in enumerate(slots):
        dest = fixup_dict.get(s, '')
        if dest and not 'RESERVED' in dest:
            bs_methods[dest] = (off_idx * 8, s)
            
    # Bridge Host slots
    cls_bridged = 0
    for h_off, h_name in sorted(host_ioservice_slots.items()):
        slot_idx = h_off // 8
        if slot_idx >= len(slots):
            continue
        s = slots[slot_idx]
        current_dest = fixup_dict.get(s, '')
        if not 'RESERVED' in current_dest:
            continue
        
        # Match name
        matched = None
        if h_name in bs_methods:
            matched = h_name
        else:
            for pfx in (mangled, 'AppleAPFSContainerScheme', 'AppleAPFSContainer', 'AppleAPFSVolume', 
                        'IOStorage', 'IOPartitionScheme', 'IOMedia', 'IOUserClient'):
                cand = h_name.replace('IOService', pfx).replace('IORegistryEntry', pfx).replace('OSObject', pfx)
                if cand in bs_methods:
                    matched = cand
                    break
        if matched:
            cls_bridged += 1
            total_bridged += 1
    print(f"Class {mangled} ({len(slots)} slots): bridged {cls_bridged} Host slots")

print(f"TOTAL BRIDGED ACROSS ALL CLASSES: {total_bridged}")
