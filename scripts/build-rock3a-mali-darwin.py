#!/usr/bin/env python3
"""Build libmfmali.a for arm64 macOS: Mesa 26.3.2's panfrost compiler (Bifrost, arch 7) plus mfmali.

Meson cannot cross-build Mesa with -Dtools=panfrost (it links a build-machine tool against the host-machine
compiler library), so the compiler's sources are compiled directly: the file list, include paths and the
generated sources (opcode tables, packers, NIR algebraic passes, which do not depend on the target) come from
the Linux configuration in build/mesa-pan-host (`scripts/build-rock3a-mali-m3.py` creates it); the target
defines come from build/mfcpu/darwin/mesa.flags. The NIR it needs is build/mfcpu/darwin/lib/libmalum_nir.a,
which the Metal bundle already links. Output: build/mali/darwin/libmfmali.a.
Usage: build-rock3a-mali-darwin.py --sdk build/MacOSX.sdk
"""
import argparse
import json
import shlex
import subprocess as sp
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / 'build/mesa-pan-host'
MALI = ROOT / 'malum-metal/rock3a/mali'
OUT = ROOT / 'build/mali/darwin'
ARCHIVES = ('libpanfrost_compiler.a.p', 'libpanfrost_bifrost.a.p', 'libpanfrost_midgard.a.p',
            'libpanfrost_model_lib.a.p', 'libpanfrost_shared.a.p', 'libpanfrost_bifrost_disasm.a.p',
            'libpanfrost_midgard_disasm.a.p', 'libpanfrost_valhall_disasm.a.p', 'libpanfrost_lib.a.p',
            'libpan-format-v7.a.p', 'libpan-arch-v7.a.p')
# The render path of the Metal bundle (mfmali.h): it also includes mfcpu's and air2nir's headers.
MFMALI = [MALI / f'mfmali_{n}.c' for n in ('nir', 'job', 'frag', 'desc', 'pipe', 'cache', 'dev', 'draw', 'pass', 'blend', 'knob')]
CPU = ROOT / 'malum-metal/rock3a/cpu'
AIR = ROOT / 'malum-air2v3d/runtime'


def includes_of(entry) -> list:
    """-I paths of a compile command, absolute (host system directories, /usr/..., are dropped), and its
    PAN_ARCH define (per-architecture sources such as pan_format.c are built once per architecture)."""
    out = []
    for a in shlex.split(entry['command']):
        if a.startswith('-DPAN_ARCH='):
            out.append(a)
        elif a.startswith('-I'):
            p = Path(a[2:])
            p = p if p.is_absolute() else (HOST / p).resolve()
            if not str(p).startswith('/usr/'):
                out.append(f'-I{p}')
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--sdk', type=Path, required=True)
    args = ap.parse_args()
    commands = json.loads((HOST / 'compile_commands.json').read_text())
    entries = [e for e in commands if any(a in e['output'] for a in ARCHIVES)]
    if len(entries) < 90:
        raise SystemExit('build/mesa-pan-host is missing or incomplete; run scripts/build-rock3a-mali-m3.py first')
    defines = [a for a in (ROOT / 'build/mfcpu/darwin/mesa.flags').read_text().split() if a.startswith('-D')]
    cross = ['--target=arm64-apple-macos15.0', '-isysroot', str(args.sdk.resolve()), '-mcpu=cortex-a55',
             f'-I{ROOT}/malum-metal/mesa/compat/include']
    OUT.mkdir(parents=True, exist_ok=True)
    # mfmali_job.c packs genxml v7 descriptors: the include set of a PAN_ARCH 7 panfrost source.
    v7 = next(e for e in commands if e['file'].endswith('pan_desc.c') and 'arch-v7' in e['output'])
    with tempfile.TemporaryDirectory(dir=OUT) as td:
        work = Path(td)
        objects = []
        for i, e in enumerate(entries):
            includes = includes_of(e)
            src = Path(e['file'])
            src = src if src.is_absolute() else (HOST / src).resolve()
            obj = work / f'{i:03d}_{src.stem}.o'
            sp.run(['clang', *cross, '-std=gnu11', '-O2', '-w', *defines, *includes, '-c', src, '-o', obj], check=True)
            objects.append(obj)
        for src in MFMALI:
            obj = work / f'mfmali_{src.stem}.o'
            sp.run(['clang', *cross, '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Wno-unused-parameter',
                    '-Wno-unused-function', '-Wno-missing-field-initializers', '-Wno-sign-compare', *defines,
                    *includes_of(v7), f'-I{MALI}', f'-I{CPU}', f'-I{AIR}', f'-I{ROOT}/malum-metal/v3d', '-c', src,
                    '-o', obj], check=True)
            objects.append(obj)
        lib = OUT / 'libmfmali.a'
        lib.unlink(missing_ok=True)
        sp.run(['llvm-ar', 'rcs', lib, *objects], check=True)
    print(f'OK {lib} ({lib.stat().st_size // 1024} KiB, {len(objects)} objects)')


if __name__ == '__main__':
    main()
