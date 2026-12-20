#!/usr/bin/env python3
from pathlib import Path
import shutil,hashlib
r=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
entry='''

## ARM64 VM checkpoint — 2026-10-28

Independent Darwin ARM64 track now produces genuine kernel serial output in QEMU raspi3b/Cortex-A53. MMU, VM memory, zones, scheduler, Mach IPC, kernel threads, logging and KDP initialize. Removed the BCM2837-only forced KDP wait; boot reaches PE_init_iokit and panics because no bcm2837 platform driver attaches. Built-in personality XML is empty/malformed. No root filesystem, shell or ARM macOS apps yet. The next work is real IOKit platform registration and interrupt/timer/storage support, not disabling the platform panic.

Evidence: arm64/logs/no-forced-kdp-01-miniuart.raw and .json; input manifests arm64/images/no-forced-kdp-01/inputs.json. Kernel SHA256 a036c68e5b4b1194e12adbeb866a4d78e5740fd8695d3d4745a85439196e94bf. Source patches and detailed reproduction/acceptance gates are in arm64/docs and arm64/README.md. X64 remaining work remains in X64-REMAINING.md; accepted VMware disks unchanged.

Build required a real AArch64 compiler, ARM header overlays and MIG target, real ARM runtimes, limited source portability fixes and a correct Mach-O/Apple device-tree/boot_args loader. Corrected boot-argument placement, Cortex-A53 CPU baseline, mandatory 64-byte entropy and /defaults node. Probe success codes are harness completion, not complete Darwin boot.
'''
for base in [r,win]:
 for name in ['NOTES.md','PLAN.md']:
  p=base/name
  with p.open('a') as f:f.write(entry)
for sub in ['tools','docs']:
 src=r/'arm64'/sub;dst=win/'arm64'/sub;dst.mkdir(parents=True,exist_ok=True)
 for p in src.iterdir():
  if p.is_file():shutil.copy2(p,dst/p.name)
logs=win/'arm64/logs';logs.mkdir(parents=True,exist_ok=True)
for p in (r/'arm64/logs').iterdir():
 if p.is_file() and not p.is_socket() and p.stat().st_size<10*1024*1024:shutil.copy2(p,logs/p.name)
for profile in ['first-kernel','no-forced-kdp-01']:
 src=r/'arm64/images'/profile;dst=win/'arm64/images'/profile;shutil.copytree(src,dst,dirs_exist_ok=True)
for name in ['README.md']:
 shutil.copy2(r/'arm64'/name,win/'arm64'/name)
a=r/'X64-REMAINING.md';b=win/'X64-REMAINING.md';assert a.read_bytes()==b.read_bytes()
print('X64 backlog copies match:',hashlib.sha256(a.read_bytes()).hexdigest())
print('Mirrored ARM tools, patches, bounded logs, loader template, and latest kernel inputs; excluded 228 MiB early trace and object tree.')