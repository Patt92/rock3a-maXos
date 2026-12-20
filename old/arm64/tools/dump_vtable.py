from pathlib import Path

lines = Path('/mnt/build/ravynOS/arm64/build/recovery-apfs-01/apfs-kernel.S').read_text().splitlines()
fixups = {}
for l in lines:
    if l.startswith('.quad _rvn_apfs_3bc7'):
        parts = [x.strip() for x in l.split(',')]
        fixups[parts[0].split()[1]] = parts[1]

base = 0x3bc7168
for off in range(0, 0x180, 8):
    s = f'_rvn_apfs_{base + off:x}'
    print(f'+{hex(off)} ({s}): {fixups.get(s, "NONE")}')
