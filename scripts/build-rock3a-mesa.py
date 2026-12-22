#!/usr/bin/env python3
"""Build the Mesa 26.3.2 NIR subset for the ROCK 3A CPU shader back end (mfcpu).

Only NIR, the compiler glue, util, blake3 and c11 are built. Meson is configured with the V3D
Vulkan driver as on the Pi, because NIR is otherwise headers-only; no driver target is built. Targets:
  host    Linux, for the host tests (tests/test_rock3a_mfcpu.py);
  darwin  arm64-apple-macos15 with the user's macOS SDK (--sdk), linked into MalumRock3aMetal.
The archive must match the pin of malum-metal/mesa/build.sh, and the project patches are applied
as there. Output: build/mfcpu/<target>/{lib/libmalum_nir.a, mesa.flags}.
"""
import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'build/downloads/src/mesa-26.3.2.tar.xz'
PIN = 'a517285df253e605b5f5cb3ed600c2b2d44540e32ce46aa118d244bec89b103d'
DEPS = ROOT / 'malum-metal/mesa'
PATCHES = [DEPS / 'patches' / f'{p}.patch' for p in ('render', 'register-pressure', 'byte-dot')]
TOOLS = ROOT / 'build/pytools/bin'
TARGETS = [
    'src/compiler/nir/libnir.a',
    'src/compiler/libcompiler.a',
    'src/util/libmesa_util.a',
    'src/util/blake3/libblake3.a',
    'src/c11/impl/libmesa_util_c11.a',
]
OPTIONS = ['-Dbuildtype=debugoptimized', '-Db_ndebug=true', '-Dvulkan-drivers=broadcom', '-Dgallium-drivers=',
           '-Dllvm=disabled', '-Dplatforms=', '-Dglx=disabled', '-Degl=disabled', '-Dgbm=disabled',
           '-Dopengl=false', '-Dgles1=disabled', '-Dgles2=disabled', '-Dvulkan-layers=', '-Dtools=',
           '-Dzstd=disabled', '-Dexpat=disabled', '-Dxmlconfig=disabled', '-Dlibunwind=disabled',
           '-Dlmsensors=disabled', '-Dvalgrind=disabled', '-Dbuild-tests=false', '-Dvideo-codecs=',
           '-Dperfetto=false', '-Dshared-glapi=disabled']


def source(out: Path) -> Path:
    digest = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
    if digest != PIN:
        raise SystemExit(f'unexpected Mesa archive {digest}')
    revision = hashlib.sha256(b''.join(p.read_bytes() for p in PATCHES)).hexdigest()
    tree = out / 'mesa'
    if (tree / '.revision').is_file() and (tree / '.revision').read_text() == revision:
        return tree
    tmp = Path(tempfile.mkdtemp(dir=out))
    sp.run(['tar', '-xf', ARCHIVE, '-C', tmp, '--strip-components', '1'], check=True)
    for patch in PATCHES:
        sp.run(['patch', '-p1', '-s', '-i', patch], cwd=tmp, check=True)
    (tmp / '.revision').write_text(revision)
    shutil.rmtree(tree, ignore_errors=True)
    tmp.rename(tree)
    return tree


def cross_file(out: Path, sdk: Path) -> Path:
    flags = ['--target=arm64-apple-macos15.0', '-isysroot', str(sdk), f'-I{DEPS}/compat/include']
    link = ['--target=arm64-apple-macos15.0', '-isysroot', str(sdk), '-fuse-ld=lld']
    text = f"""[binaries]
c = 'clang'
cpp = 'clang++'
objc = 'clang'
ar = 'llvm-ar'
strip = 'llvm-strip'
pkg-config = 'false'
[built-in options]
c_args = {flags!r}
cpp_args = {flags + ['-stdlib=libc++']!r}
c_link_args = {link!r}
cpp_link_args = {link + ['-stdlib=libc++']!r}
[host_machine]
system = 'darwin'
subsystem = 'macos'
kernel = 'xnu'
cpu_family = 'aarch64'
cpu = 'aarch64'
endian = 'little'
"""
    path = out / 'darwin-arm64.cross'
    path.write_text(text)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', choices=('host', 'darwin'), required=True)
    ap.add_argument('--sdk', type=Path, help='extracted MacOSX.sdk (darwin only)')
    args = ap.parse_args()
    out = ROOT / 'build/mfcpu' / args.target
    out.mkdir(parents=True, exist_ok=True)
    tree = source(out)
    build = out / 'mesa-build'
    env = dict(os.environ, PATH=f'{TOOLS}:{os.environ["PATH"]}')
    if not (build / 'build.ninja').is_file():
        extra = ['--cross-file', str(cross_file(out, args.sdk.resolve()))] if args.target == 'darwin' else []
        if args.target == 'host':
            extra += ['-Dc_args=-fPIC', '-Dcpp_args=-fPIC']
            # clang like the Darwin build: C leaves the order of argument evaluation open and GCC differs,
            # so nested nir_builder calls would emit instructions in another order than on the board and
            # the host-built shader cache keys (malum-metal/rock3a/mali/mfmali_cache.h) would not match
            env.update(CC='clang', CXX='clang++')
        sp.run([TOOLS / 'meson', 'setup', build, tree, '--wrap-mode=nodownload', *extra, *OPTIONS],
               env=env, check=True)
    sp.run([TOOLS / 'ninja', '-C', build, *TARGETS], env=env, check=True)
    lib = out / 'lib'
    lib.mkdir(exist_ok=True)
    combined = lib / 'libmalum_nir.a'
    combined.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        objects = []
        for i, target in enumerate(TARGETS):
            part = Path(tmp) / str(i)
            part.mkdir()
            archive = build / target
            if archive.read_bytes()[:8] == b'!<thin>\n':  # meson's thin archives on Linux
                for member in sp.check_output(['llvm-ar', 't', archive], text=True).split():
                    shutil.copy(archive.parent / member, part / Path(member).name)
            else:
                sp.run(['llvm-ar', 'x', archive], cwd=part, check=True)
            for obj in part.iterdir():
                renamed = obj.with_name(f'{i}_{obj.name}')
                obj.rename(renamed)
                objects.append(str(renamed))
        sp.run(['llvm-ar', 'rcs', combined, *objects], check=True)
    includes = [DEPS / 'compat/include', tree / 'include', tree / 'src', tree / 'src/compiler/nir',
                tree / 'src/gallium/include', tree / 'src/mesa', build / 'src', build / 'src/compiler',
                build / 'src/compiler/nir']
    # The configuration defines (endianness, pthreads, builtins) meson gave the NIR sources.
    entry = next(e for e in json.loads((build / 'compile_commands.json').read_text())
                 if '/compiler/nir/' in e['file'])
    defines = [a for a in shlex.split(entry['command']) if a.startswith('-D') and not a.startswith('-DPACKAGE_')]
    (out / 'mesa.flags').write_text(' '.join([*(f'-I{p}' for p in includes), *defines]) + '\n')
    print(f'OK {combined} ({combined.stat().st_size // 1024} KiB)')


if __name__ == '__main__':
    main()
