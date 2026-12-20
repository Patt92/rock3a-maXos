#!/usr/bin/env python3
"""Build the isolated CPU raster test as a macOS arm64 Mach-O, using clang and LLD on Linux."""
import argparse
import hashlib
from pathlib import Path
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
METAL = ROOT/'malum-metal'
TOOLS = ROOT/'malum-kext/tools'


def raster_source():
    # Keep the original C section unchanged. Reject unrecognized source boundaries.
    source = (METAL/'MalumV3DMetal.m').read_text()
    marker = '    RV_VS_UNKNOWN = 0,'
    end = '/* ---- rv_* diagnostics:'
    if source.count(marker) != 1 or source.count(end) != 1:
        raise ValueError('CPU raster section changed; check boundaries')
    start = source.rindex('enum {', 0, source.index(marker))
    section = source[start:source.index(end, start)]
    if section.count('static void rv_raster_tri(') != 1:
        raise ValueError('Missing rasterizer')
    return '#include "pixels.h"\n#ifndef R3_CROSS\n#include <math.h>\n#endif\ntypedef unsigned long NSUInteger;\n' + section


# Link-only symbol lists, as in malum-metal/build_malum_metal.py. No code or SDK from the target.
IMPORTS = {
    'System': 'mach_task_self_ mach_absolute_time mach_timebase_info usleep printf fprintf puts '
              '__stderrp __stdoutp setbuf strcmp memset memcpy memcmp bzero __stack_chk_fail __stack_chk_guard',
    'CoreFoundation': 'CFDictionaryCreateMutable CFNumberCreate CFDictionarySetValue CFRelease '
                      'kCFTypeDictionaryKeyCallBacks kCFTypeDictionaryValueCallBacks',
    'IOSurface': 'kIOSurfaceWidth kIOSurfaceHeight kIOSurfaceBytesPerRow kIOSurfaceBytesPerElement '
                 'kIOSurfacePixelFormat kIOSurfaceAllocSize IOSurfaceCreate IOSurfaceGetID IOSurfaceGetWidth '
                 'IOSurfaceGetHeight IOSurfaceGetBytesPerRow IOSurfaceGetBytesPerElement IOSurfaceGetPixelFormat '
                 'IOSurfaceGetPlaneCount IOSurfaceLock IOSurfaceUnlock IOSurfaceGetBaseAddress IOSurfaceGetAllocSize',
    'IOKit': 'kIOMainPortDefault IOServiceNameMatching IOServiceGetMatchingService IOServiceOpen '
             'IOServiceClose IOObjectRelease IOConnectCallScalarMethod IOConnectCallMethod',
}


def build(out, metal=False):
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        work = Path(td)
        (work/'rv_cpu.inc').write_text(raster_source())
        (work/'string.h').write_text('''#pragma once
#include <stddef.h>
extern void *memcpy(void *, const void *, size_t);
extern void *memset(void *, int, size_t);
extern int memcmp(const void *, const void *, size_t);
extern int strcmp(const char *, const char *);
''')
        imports = []
        libraries = dict(IMPORTS)
        if metal:
            libraries['System'] += ' malloc calloc free'
            libraries['CoreFoundation'] += ' CFRetain'
            libraries['Metal'] = 'MTLCopyAllDevices MTLCreateSystemDefaultDevice'
            libraries['Foundation'] = 'NSLog'
            libraries['objc'] = ('objc_msgSend objc_msgSendSuper2 objc_alloc objc_alloc_init objc_retain '
                                 'objc_release objc_autorelease objc_autoreleasePoolPush objc_autoreleasePoolPop '
                                 'objc_opt_class objc_opt_isKindOfClass objc_opt_self _objc_empty_cache '
                                 'object_getClassName')
        for lib, symbols in libraries.items():
            target = '/usr/lib/libSystem.B.dylib' if lib == 'System' else (
                f'/System/Library/Frameworks/{lib}.framework/Versions/A/{lib}')
            if lib == 'objc':
                target = '/usr/lib/libobjc.A.dylib'
            elif lib == 'Foundation':
                target = '/System/Library/Frameworks/Foundation.framework/Versions/C/Foundation'
            names = ', '.join('_'+name for name in symbols.split())
            classes = {'Foundation': 'NSObject, NSString, NSError',
                       'Metal': '_MTLDevice, MTLTextureDescriptor, MTLRenderPassDescriptor, '
                                'MTLRenderPipelineDescriptor, MTLSamplerDescriptor'}
            extra = ('\n    objc-classes: [ '+classes[lib]+' ]') if lib in classes else ''
            if lib == 'System':
                names += ', dyld_stub_binder'
            stub = work/(lib+'.tbd')
            stub.write_text(f'''--- !tapi-tbd
tbd-version: 4
targets: [ arm64-macos ]
install-name: '{target}'
exports:
  - targets: [ arm64-macos ]
    symbols: [ {names} ]{extra}
...
''')
            imports.append(stub)
        obj = work/'cpu.o'
        flags = ['-DR3_METAL'] if metal else ['-DR3_CPU']
        sp.run(['clang','-target','arm64-apple-macos13.0','-mcpu=cortex-a55','-std=gnu17','-O2',
                '-ffreestanding','-fstack-protector-strong','-Wall','-Wextra','-Werror',*flags,'-DR3_CROSS',
                '-I',work,'-I',METAL,'-I',METAL/'compositor','-c',TOOLS/'rock3a-present.c','-o',obj],
               check=True, timeout=60)
        objects = [obj]
        if metal:
            for source in (METAL/'rock3a/Device.m', ROOT/'tests/metal/rock3a_commands.m'):
                device = work/(source.stem+'.o')
                sp.run(['clang','-target','arm64-apple-macos13.0','-mcpu=cortex-a55','-std=gnu17','-O2',
                        '-ffreestanding','-fstack-protector-strong','-Wall','-Wextra','-Werror','-DR3_CROSS',
                        '-I',work,'-I',TOOLS,'-I',METAL,'-I',METAL/'compositor','-c',source,
                        '-o',device],check=True,timeout=60)
                objects.append(device)
        binary = work/'cpu'
        sp.run(['ld64.lld','-arch','arm64','-platform_version','macos','13.0','13.0','-adhoc_codesign',
                '-o',binary,*objects,*imports],check=True, timeout=30)
        binary.rename(out)
    print(out, hashlib.sha256(out.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--metal', action='store_true', help='Build isolated Metal descriptor/CPU device test')
    args = parser.parse_args()
    build(args.out, args.metal)
