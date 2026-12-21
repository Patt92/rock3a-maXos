#!/usr/bin/env python3
"""Build malum-kext/tools/rock3a-mali.c as an ad-hoc signed macOS arm64 Mach-O, using clang and LLD on Linux.

Imports are link-only TAPI stubs for the board's system libraries; no SDK or target code is used.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT/'malum-kext/tools'
IMPORTS = {
    '/usr/lib/libSystem.B.dylib': 'mach_task_self_ printf fprintf setbuf strcmp memcmp memcpy memset open read close '
                                  'mmap munmap '
                                  '__stderrp __stdoutp '
                                  '__stack_chk_fail __stack_chk_guard dyld_stub_binder',
    '/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit':
        'kIOMainPortDefault IOServiceNameMatching IOServiceGetMatchingService IOServiceOpen IOServiceClose '
        'IOObjectRelease IOConnectCallScalarMethod IOConnectCallMethod',
    '/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation':
        'CFDictionaryCreateMutable CFNumberCreate CFDictionarySetValue CFRelease kCFTypeDictionaryKeyCallBacks '
        'kCFTypeDictionaryValueCallBacks',
    '/System/Library/Frameworks/IOSurface.framework/Versions/A/IOSurface':
        'kIOSurfaceWidth kIOSurfaceHeight kIOSurfaceBytesPerRow kIOSurfaceBytesPerElement kIOSurfacePixelFormat '
        'kIOSurfaceAllocSize IOSurfaceCreate IOSurfaceGetID IOSurfaceGetAllocSize IOSurfaceLock IOSurfaceUnlock '
        'IOSurfaceGetBaseAddress',
}


def build(out):
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        work = Path(td)
        (work/'string.h').write_text('#pragma once\n#include <stddef.h>\nextern int strcmp(const char *, const char *);\n'
                                     'extern int memcmp(const void *, const void *, size_t);\n'
                                     'extern void *memcpy(void *, const void *, size_t);\n'
                                     'extern void *memset(void *, int, size_t);\n')
        stubs = []
        for i, (install, symbols) in enumerate(IMPORTS.items()):
            names = ', '.join('_'+s if s != 'dyld_stub_binder' else s for s in symbols.split())
            stub = work/f'lib{i}.tbd'
            stub.write_text(f"--- !tapi-tbd\ntbd-version: 4\ntargets: [ arm64-macos ]\ninstall-name: '{install}'\n"
                            f"exports:\n  - targets: [ arm64-macos ]\n    symbols: [ {names} ]\n...\n")
            stubs.append(stub)
        obj, binary = work/'mali.o', work/'rock3a-mali'
        sp.run(['clang', '-target', 'arm64-apple-macos13.0', '-mcpu=cortex-a55', '-std=gnu17', '-O2', '-ffreestanding',
                '-fstack-protector-strong', '-Wall', '-Wextra', '-Werror', '-DR3_CROSS', '-include', 'string.h',
                '-I', work, '-I', TOOLS, '-c', TOOLS/'rock3a-mali.c', '-o', obj], check=True, timeout=60)
        sp.run(['ld64.lld', '-arch', 'arm64', '-platform_version', 'macos', '13.0', '13.0', '-adhoc_codesign',
                '-o', binary, obj, *stubs], check=True, timeout=30)
        binary.rename(out)
    print(out, hashlib.sha256(out.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    build(parser.parse_args().out)
