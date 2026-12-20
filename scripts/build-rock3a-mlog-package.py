#!/usr/bin/env python3
"""Assemble build/ROCK3A-MLog (Mac package for scripts/rock3a-mlog.py) from build/rock3a-boot-mlog and
the BOOT v2 files. Usage: build-rock3a-mlog-package.py [OUT_DIR]"""
import hashlib
import runpy
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_NEW = ROOT/'build/rock3a-boot-mlog'
SRC_OLD = ROOT/'build/rock3a-boot-v2'
out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT/'build/ROCK3A-MLog'
guide = (out/'ANLEITUNG.md').read_bytes() if (out/'ANLEITUNG.md').is_file() else None
if out.exists():
    shutil.rmtree(out)
(out/'NEW').mkdir(parents=True)
(out/'OLD').mkdir()
files = {
    'run.py': ROOT/'scripts/rock3a-mlog.py', 'logfix.py': ROOT/'scripts/rock3a-logfix.py',
    'reader.py': ROOT/'scripts/rock3a-mlog-read.py', 'drive.py': ROOT/'build/ROCK3A-Logfix/drive.py',
    'base.sha256': ROOT/'build/ROCK3A-Logfix/base.sha256',
    'rock3a-present.c': ROOT/'malum-kext/tools/rock3a-present.c',
    'rock3a-present.h': ROOT/'malum-kext/tools/rock3a-present.h',
    'rock3a-raster.h': ROOT/'malum-kext/tools/rock3a-raster.h',
    'pixels.h': ROOT/'malum-metal/pixels.h',
    'fragment_inputs.h': ROOT/'malum-metal/compositor/fragment_inputs.h',
    'fragment_blend.h': ROOT/'malum-metal/compositor/fragment_blend.h',
    'programm.py': ROOT/'scripts/rock3a-programm.py',
    'ssh.py': ROOT/'scripts/rock3a-ssh.py',
    'session.py': ROOT/'scripts/rock3a-session.py',
    'ssh-helper.py': ROOT/'scripts/rock3a-ssh-helper.py',
    'NEW/malum_mlog.img': SRC_NEW/'malum_mlog.img', 'NEW/boot.scr': SRC_NEW/'boot.scr',
    'NEW/boot.cmd': SRC_NEW/'boot.cmd', 'NEW/MLOGLAYOUT.JSON': SRC_NEW/'MLOGLAYOUT.JSON',
    'OLD/boot.scr': SRC_OLD/'boot.scr', 'OLD/boot.cmd': SRC_OLD/'boot.cmd',
}
raster = runpy.run_path(str(ROOT/'scripts/build-rock3a-raster.py'))['raster_source']().encode()
(out/'rv_cpu.inc').write_bytes(raster)
lines = [f'{hashlib.sha256(raster).hexdigest()}  rv_cpu.inc\n']
for name, src in files.items():
    shutil.copyfile(src, out/name)
    lines.append(f'{hashlib.sha256((out/name).read_bytes()).hexdigest()}  {name}\n')
(out/'MANIFEST.sha256').write_text(''.join(lines))
if guide:
    (out/'ANLEITUNG.md').write_bytes(guide)
print(out)
