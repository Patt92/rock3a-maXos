#!/usr/bin/env python3
"""Build static LLVM 23.1.7 for arm64-apple-macos15 (the ROCK 3A CPU shader back end, mfcpu).

air2nir reads AIR bitcode, links stitched functions and runs a small pass pipeline, so only the
libraries behind Core, BitReader, Linker, Target (data layout) and the PassBuilder are built; no code
generator (LLVM_TARGETS_TO_BUILD is empty) and no tools. Cross-built on Linux with clang/ld64.lld and
the user's macOS SDK (--sdk, extracted from build/MacOSX.sdk.tgz); LLVM's own native step builds the
matching llvm-tblgen from the same tree. Output: build/mfcpu/darwin/llvm/{lib/libLLVM*.a, include}
and llvm.flags (include flags for the sources that use the C++ API).
"""
import argparse
import hashlib
import os
import shutil
import subprocess as sp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'build/downloads/src/llvm-project-23.1.7.src.tar.xz'
PIN = 'dad1251bcc0b96000c6dc68097b571b7de9794cb77c30c0adbd35d297de6923c'
TREE = ROOT / 'build/darwin-src/llvm-project-23.1.7.src'
TOOLS = ROOT / 'build/pytools/bin'
TRIPLE = 'arm64-apple-macos15.0'
TARGETS = ['LLVMPasses', 'LLVMBitReader', 'LLVMLinker', 'LLVMTarget']


def source() -> Path:
    stamp = TREE / '.malum-pin'
    if stamp.is_file() and stamp.read_text() == PIN:
        return TREE
    digest = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
    if digest != PIN:
        raise SystemExit(f'unexpected LLVM archive {digest}')
    shutil.rmtree(TREE, ignore_errors=True)
    TREE.parent.mkdir(parents=True, exist_ok=True)
    sp.run(['tar', '-xf', ARCHIVE, '-C', TREE.parent], check=True)
    stamp.write_text(PIN)
    return TREE


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--sdk', type=Path, required=True, help='extracted MacOSX.sdk')
    ap.add_argument('-j', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    sdk = args.sdk.resolve()
    tree = source()
    out = ROOT / 'build/mfcpu/darwin/llvm'
    build = out / 'build'
    env = dict(os.environ, PATH=f'{TOOLS}:{os.environ["PATH"]}')
    flags = f'--target={TRIPLE} -mcpu=cortex-a55'
    if not (build / 'build.ninja').is_file():
        build.mkdir(parents=True, exist_ok=True)
        sp.run([TOOLS / 'cmake', '-G', 'Ninja', '-S', tree / 'llvm', '-B', build,
                '-DCMAKE_BUILD_TYPE=Release',
                '-DCMAKE_SYSTEM_NAME=Darwin', '-DCMAKE_SYSTEM_PROCESSOR=arm64', '-DCMAKE_OSX_ARCHITECTURES=arm64',
                f'-DCMAKE_OSX_SYSROOT={sdk}', '-DCMAKE_OSX_DEPLOYMENT_TARGET=15.0',
                '-DCMAKE_C_COMPILER=clang', '-DCMAKE_CXX_COMPILER=clang++',
                f'-DCMAKE_C_COMPILER_TARGET={TRIPLE}', f'-DCMAKE_CXX_COMPILER_TARGET={TRIPLE}',
                f'-DCMAKE_C_FLAGS={flags}', f'-DCMAKE_CXX_FLAGS={flags} -stdlib=libc++',
                '-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld', '-DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=lld',
                '-DCMAKE_AR=/usr/bin/llvm-ar', '-DCMAKE_RANLIB=/usr/bin/llvm-ranlib',
                '-DCMAKE_LIBTOOL=/usr/bin/llvm-libtool-darwin',
                '-DCMAKE_INSTALL_NAME_TOOL=/usr/bin/llvm-install-name-tool',
                f'-DLLVM_HOST_TRIPLE={TRIPLE}', f'-DLLVM_DEFAULT_TARGET_TRIPLE={TRIPLE}',
                '-DLLVM_TARGETS_TO_BUILD=', '-DLLVM_ENABLE_PROJECTS=', '-DLLVM_ENABLE_RUNTIMES=',
                '-DLLVM_ENABLE_ASSERTIONS=OFF', '-DLLVM_ENABLE_RTTI=OFF', '-DLLVM_ENABLE_EH=OFF',
                '-DLLVM_ENABLE_ZLIB=OFF', '-DLLVM_ENABLE_ZSTD=OFF', '-DLLVM_ENABLE_LIBXML2=OFF',
                '-DLLVM_ENABLE_LIBEDIT=OFF', '-DLLVM_ENABLE_LIBPFM=OFF', '-DLLVM_ENABLE_CURL=OFF',
                '-DLLVM_ENABLE_HTTPLIB=OFF', '-DLLVM_ENABLE_FFI=OFF', '-DLLVM_ENABLE_THREADS=ON',
                '-DLLVM_ENABLE_PIC=ON', '-DLLVM_BUILD_TOOLS=OFF', '-DLLVM_BUILD_UTILS=OFF',
                '-DLLVM_INCLUDE_TOOLS=OFF', '-DLLVM_INCLUDE_UTILS=OFF', '-DLLVM_INCLUDE_TESTS=OFF',
                '-DLLVM_INCLUDE_EXAMPLES=OFF', '-DLLVM_INCLUDE_BENCHMARKS=OFF', '-DLLVM_INCLUDE_DOCS=OFF',
                '-DLLVM_ENABLE_BINDINGS=OFF', '-DLLVM_ENABLE_OCAMLDOC=OFF', '-DLLVM_BUILD_LLVM_DYLIB=OFF',
                '-DLLVM_ENABLE_PLUGINS=OFF', '-DLLVM_ENABLE_TELEMETRY=OFF',
                # the native llvm-tblgen/llvm-min-tblgen: host compiler, no Darwin flags
                '-DCROSS_TOOLCHAIN_FLAGS_NATIVE=-DCMAKE_C_COMPILER=clang;-DCMAKE_CXX_COMPILER=clang++;'
                f'-DCMAKE_MAKE_PROGRAM={TOOLS / "ninja"}'],
               env=env, check=True)
    sp.run([TOOLS / 'ninja', '-C', build, f'-j{args.j}', *TARGETS], env=env, check=True)
    lib = out / 'lib'
    shutil.rmtree(lib, ignore_errors=True)
    lib.mkdir(parents=True)
    archives = sorted((build / 'lib').glob('libLLVM*.a'))
    for a in archives:
        shutil.copy(a, lib / a.name)
    includes = [tree / 'llvm/include', build / 'include']
    (out / 'llvm.flags').write_text(' '.join(f'-I{p}' for p in includes) + '\n')
    total = sum(a.stat().st_size for a in archives) // (1024 * 1024)
    print(f'OK {lib} ({len(archives)} archives, {total} MiB)')


if __name__ == '__main__':
    main()
