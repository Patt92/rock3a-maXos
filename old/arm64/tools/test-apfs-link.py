import json, shlex, subprocess, os
STEM = 'kernel-recovery-85-native-quarantine-objects-hardware'
NATIVE = '/mnt/build/ravynOS/arm64/build/recovery-native-sandbox-85'
UTIL = '/mnt/build/ravynOS/arm64/build/recovery-utilities-88'
APFS = '/mnt/build/ravynOS/arm64/build/recovery-apfs-01'
XNU = '/mnt/build/ravynOS/arm64/build/xnu/DEVELOPMENT_ARM64_BCM2837'
TC = '/mnt/build/ravynOS/build/Toolchains/Default.xctoolchain/usr'

command = shlex.split(json.loads(open(f'{NATIVE}/{STEM}.json').read())['command'])
command[command.index('-Wl,-force_load,/mnt/build/ravynOS/arm64/build/recovery-native-sandbox-85/libiosurface-native-surface.a')] = f'-Wl,-force_load,{UTIL}/libiosurface-with-pl050.a'
command.insert(-2, f'-Wl,-force_load,{APFS}/libapfs_kernel.a')
command[-1] = f'{APFS}/test-kernel.candidate'

filelist_position = command.index('-filelist') + 1
original_list = open(command[filelist_position]).read()
for subsystem, name in (('osfmk', 'machine_task.o'), ('bsd', 'kern_exec.o'), ('bsd', 'kern_ravyn_rootless.o')):
    old_object = f'{XNU}/{subsystem}/DEVELOPMENT/{name}'
    original_list = original_list.replace(old_object, f'{UTIL}/{name}')
private_list = f'{APFS}/test-link.filelist'
open(private_list, 'w').write(original_list)
command[filelist_position] = private_list

env = os.environ.copy()
env['LD_LIBRARY_PATH'] = f'/mnt/build/ravynOS/build/host/lib:{TC}/lib'
p = subprocess.run(command, cwd=XNU, env=env, capture_output=True, text=True)
print('Returncode:', p.returncode)
if p.returncode != 0:
    for line in p.stderr.splitlines()[:50]:
        print(line)
else:
    print('Link succeeded! Output size:', os.path.getsize(command[-1]))
