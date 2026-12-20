#!/usr/bin/env python3
"""Build only an isolated graphics family, preserving canonical source/objects."""
from pathlib import Path
import difflib
import hashlib
import json
import os
import shutil
import struct
import subprocess

root = Path('/mnt/build/ravynOS')
canonical = root / 'src/ravynos'
work = root / 'build/smp-framebuffer-close-src'
extension = work / 'Kernel/Extensions/IOGraphics'
obj = root / 'build/obj-smp-framebuffer-close'
relative = 'Kernel/Extensions/IOGraphics/IOGraphicsFamily/IOFramebuffer.cpp'
original = (canonical / relative).read_text()
original_hash = hashlib.sha256((canonical / relative).read_bytes()).hexdigest()
if not extension.exists():
    shutil.copytree(canonical / 'Kernel/Extensions/IOGraphics', extension)
    for name in ('IOHIDFamily', 'IOPCIFamily', 'IOACPIFamily'):
        (extension.parent / name).symlink_to(canonical / 'Kernel/Extensions' / name, target_is_directory=True)
if not obj.exists():
    shutil.copytree(root / 'build/obj/IOGraphics-family', obj)
edited = original
private_start = 'struct IOFramebufferPrivate\n{\n'
assert edited.count(private_start) == 1
edited = edited.replace(private_start, private_start +
    '    IOInterruptEventSource *fCloseWorkES;\n    bool fClosePending;\n')
release = '''#if 0
    RELEASE_EVENT_SOURCE(gIOFBSystemWorkLoop, __private->fCloseWorkES);
#endif'''
assert edited.count(release) == 1
edited = edited.replace(release, release.replace('#if 0\n', '').replace('\n#endif', ''))
allocation = '''#if 0
        __private->fCloseWorkES = IOInterruptEventSource::interruptEventSource(this,
            OSMemberFunctionCast(IOInterruptEventSource::Action, this,
                &IOFramebuffer::closeWork));
        if (!static_cast<bool>(__private->fCloseWorkES)) return false;
        gIOFBSystemWorkLoop->addEventSource(__private->fCloseWorkES);
#endif'''
assert edited.count(allocation) == 1
edited = edited.replace(allocation, allocation.replace('#if 0\n', '').replace('\n#endif', ''))
handshake = '''#if 0
    __private->fClosePending = true;
    do {
        __private->fCloseWorkES->interruptOccurred(0, 0, 0);
        FBWL(this)->sleepGate(&__private->fClosePending, THREAD_UNINT);
    } while (__private->fClosePending);
#endif'''
assert edited.count(handshake) == 1
edited = edited.replace(handshake, handshake.replace('#if 0\n', '').replace('\n#endif', ''))
completion = '''    //__private->fClosePending = false;
    //FBWL(this)->wakeupGate(&__private->fClosePending, kManyThreadWakeup);'''
assert edited.count(completion) == 1
edited = edited.replace(completion, '''    __private->fClosePending = false;
    FBWL(this)->wakeupGate(&__private->fClosePending, kManyThreadWakeup);
    IOLog("RAVYN-IOFB-CLOSE %s owner_cleared=%d\\n", thisName,
        fServerConnect == NULL);''')
(work / relative).write_text(edited)
# Copied dependency files retain absolute paths to the canonical source. Force
# this translation unit's dependency scan to resolve the isolated edited file.
for name in ('IOFramebuffer.o', '.depend.IOFramebuffer.o'):
    (obj / name).unlink(missing_ok=True)
patch = root / 'patches/smp-framebuffer-close.patch'
patch.write_text(''.join(difflib.unified_diff(original.splitlines(keepends=True), edited.splitlines(keepends=True),
    fromfile='a/' + relative, tofile='b/' + relative)))
tc = root / 'build/Toolchains/Default.xctoolchain'
sdk = root / 'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
env = os.environ.copy()
env['MAKEOBJDIR'] = str(obj)
env['LD_LIBRARY_PATH'] = str(root / 'build/host/lib') + ':' + str(tc / 'usr/lib')
variables = dict(ROOT_SOURCE_DIR=canonical, ROOT_BINARY_DIR=root / 'build', TOOLCHAIN=tc,
    RAVYN_SDKROOT=sdk, SDKROOT=sdk, GRAPHICS_COMPONENT='family', MACHINE='x86_64',
    MACHINE_ARCH='x86_64', MACHINE_CPUARCH='x86_64', MACOS_VERSION_MIN='10.15',
    MK_AUTO_OBJ='no', SUBDIR='', CC=str(tc / 'usr/bin/clang') + ' -target x86_64-apple-darwin19.6',
    CXX=str(tc / 'usr/bin/clang++') + ' -target x86_64-apple-darwin19.6', LD=tc / 'usr/bin/ld64',
    LINKER_TYPE='mac', LINKER_VERSION='100000')
command = ['bmake', '-C', str(extension), '-m', str(canonical / 'BSD/share/mk')]
command += [key + '=' + str(value) for key, value in variables.items()] + ['-j4', 'all']
with (root / 'logs/smp-framebuffer-close-build-v2.log').open('w') as log:
    subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
assert b'RAVYN-IOFB-CLOSE' in (obj / 'IOGraphicsFamily.kext/Contents/MacOS/IOGraphicsFamily').read_bytes()
args = (root / 'logs/kernelcache-smp-commpage-order-command.txt').read_text().splitlines()
cache = root / 'images/kernelcache-smp-framebuffer-close-v2'
args[1] = str(cache)
old_family = str(root / 'build/obj/IOGraphics-family/IOGraphicsFamily.kext')
assert old_family in args
args[args.index(old_family)] = str(obj / 'IOGraphicsFamily.kext')
(root / 'logs/kernelcache-smp-framebuffer-close-v2-command.txt').write_text('\n'.join(args) + '\n')
with (root / 'logs/kernelcache-smp-framebuffer-close-v2.log').open('w') as log:
    result = subprocess.run(args, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
data = cache.read_bytes()
assert data[:8] == b'compnull' and len(data) == 384 + struct.unpack_from('>I', data, 12)[0]
assert data[384:388] == bytes.fromhex('cffaedfe')
assert 'Finished!' in (root / 'logs/kernelcache-smp-framebuffer-close-v2.log').read_text()
fat = cache.with_name(cache.name + '-fat')
fat.write_bytes(struct.pack('>7I', 0xcafebabe, 1, 0x1000007, 3, 28, len(data), 0) + data)
assert original_hash == hashlib.sha256((canonical / relative).read_bytes()).hexdigest()
metadata = dict(source=str(work / relative), canonical_source_unchanged_sha256=original_hash,
    modified_source_sha256=hashlib.sha256((work / relative).read_bytes()).hexdigest(),
    patch_sha256=hashlib.sha256(patch.read_bytes()).hexdigest(), command=command,
    prelink_tool_exit=result.returncode, cache_sha256=hashlib.sha256(fat.read_bytes()).hexdigest(),
    kernel=str(args[2]), kernel_sha256=hashlib.sha256((root / args[2]).read_bytes()).hexdigest())
(root / 'logs/smp-framebuffer-close-build-v2.json').write_text(json.dumps(metadata, indent=2) + '\n')
subprocess.run(['python3', str(root / 'tools/build-efi-image.py'), '--loader',
    str(root / 'build/smp-reliability-original-loader.efi'), '--cache', str(fat), '--plist',
    str(root / 'build/catalina-smp-pmem2048-boot.plist'), '--name', 'services-smp-framebuffer-close-v2'], check=True)
print(json.dumps(metadata, indent=2))
