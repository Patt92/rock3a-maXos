#!/usr/bin/env python3
"""Create a sparse, MBR/FAT32 transfer disk readable by the Catalina VM."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path('/mnt/build/ravynOS')
STAGE = ROOT / 'build/monterey-transfer-stage'
OUTDIR = ROOT / 'build/monterey-transfer-media'
IMAGE = OUTDIR / 'monterey-transfer.raw'
SIZE = 40 * 1024**3
if not STAGE.is_dir():
    raise SystemExit(f'missing transfer stage: {STAGE}')
if IMAGE.exists() or OUTDIR.exists():
    raise SystemExit(f'refusing to overwrite existing media path: {OUTDIR}')
OUTDIR.mkdir()
with IMAGE.open('xb') as f:
    f.truncate(SIZE)

def run(args, **kwargs):
    print('+', ' '.join(map(str, args)), flush=True)
    return subprocess.run(args, check=True, **kwargs)

loop = None
mountpoint = Path(tempfile.mkdtemp(prefix='monterey-transfer-mount-', dir=str(ROOT / 'build')))
mounted = False
try:
    table = 'label: dos\nunit: sectors\n\nstart=2048, type=c\n'
    run(['sfdisk', '--label', 'dos', str(IMAGE)], input=table, text=True)
    loop = run(['sudo', '-n', 'losetup', '--find', '--show', '--partscan', str(IMAGE)], capture_output=True, text=True).stdout.strip()
    part = loop + 'p1'
    run(['sudo', '-n', 'mkfs.fat', '-F', '32', '-n', 'MONTEREY', part])
    run(['sudo', '-n', 'mount', '-t', 'vfat', '-o', 'uid=1000,gid=1000,umask=022', part, str(mountpoint)])
    mounted = True
    shutil.copytree(STAGE, mountpoint / 'MONTEREY', dirs_exist_ok=True, copy_function=shutil.copyfile)
    run(['sync'])
    run(['sudo', '-n', 'umount', str(mountpoint)])
    mounted = False
    run(['sudo', '-n', 'fsck.fat', '-n', part])
    print(f'created {IMAGE}; virtual_size={SIZE}; loop={loop}; filesystem=FAT32')
finally:
    if mounted:
        subprocess.run(['sudo', '-n', 'umount', str(mountpoint)], check=False)
    if loop:
        subprocess.run(['sudo', '-n', 'losetup', '-d', loop], check=False)
    try:
        mountpoint.rmdir()
    except OSError:
        pass
