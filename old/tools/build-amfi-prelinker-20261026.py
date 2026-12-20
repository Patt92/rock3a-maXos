from pathlib import Path
import hashlib
import json
import os
import subprocess

r = Path('/mnt/build/ravynOS')
repo = r/'src/ravynos'
src = repo/'Developer/Default.xctoolchain/plktool'
tc = r/'build/Toolchains/Default.xctoolchain'
out = r/'build/monterey-amfi-tools-20261026'
out.mkdir(exist_ok=True)
flags = ['-I'+str(p) for p in [r/'build/host/include', repo/'Kernel/kext_tools/FILES/3rd', repo/'Developer/Default.xctoolchain/include', repo/'Kernel/xnu/libkern', repo/'Kernel/IOKitUser/kext.subproj', repo/'Kernel/IOKitUser']]
for name in ['Availability.h', 'AvailabilityInternal.h', 'AvailabilityMacros.h', 'AvailabilityVersions.h']:
    flags += ['-include', str(repo/'Developer/Default.xctoolchain/include'/name)]
flags += ['-D__APPLE_CPP__', '-D__LITTLE_ENDIAN__', '-DDEPLOYMENT_TARGET_LINUX=1', '-DTARGET_OS_LINUX=1', '-DTARGET_OS_MAC=0', '-DTARGET_OS_UNIX=1', '-w', '-g', '-O0']
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(r/'build/host/lib')+':'+str(tc/'usr/lib')
commands = []
objects = []
log = r/'logs/build-amfi-prelinker-20261026.log'
with log.open('w') as stream:
    for name in ['plktool.c', 'kext.c', 'macho.c', 'IOCFSerialize.c']:
        source = src/name if name != 'IOCFSerialize.c' else repo/'Kernel/IOKitUser'/name
        target = out/(Path(name).stem+'.o')
        command = ['/usr/bin/clang', *flags, '-c', str(source), '-o', str(target)]
        commands.append(command)
        result = subprocess.run(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            break
        objects.append(str(target))
    else:
        binary = out/'plktool-amfi-v80'
        command = ['/usr/bin/clang++', '-o', str(binary), *objects, '-L'+str(r/'build/host/lib'), '-L'+str(tc/'usr/lib'), '-lkxld', '-lmacho', '-lstuff', '-lCoreFoundation', '-luuid', '-lssl', '-lcrypto', '-lz', '-lbsd']
        commands.append(command)
        result = subprocess.run(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
report = {'commands': commands, 'exit': result.returncode, 'log': str(log), 'apple_executable_changes': False}
if result.returncode == 0:
    report.update(binary=str(binary), binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
for base in [r, Path('/mnt/c/Users/Whoever/Documents/ravynOS')]:
    (base/'logs/build-amfi-prelinker-20261026.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k != 'commands'}, indent=2))
print('\n'.join(log.read_text().splitlines()[-20:]))
raise SystemExit(result.returncode)
