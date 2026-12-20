#!/usr/bin/env python3
"""Configure only a new independent four-vCPU SMP runtime profile."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess

root = Path('/mnt/build/ravynOS')
win = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
dest = win / 'vmware/smp-start-contract-4cpu'
vmx = dest / 'smp-start-contract-4cpu.vmx'
source = win / 'vmware/apple-services-smp-test2/apple-services-smp-test2.vmx'
disk = dest / 'catalina-root.vmdk'
efi = root / 'images/services-smp-start-contract.vmdk'
assert dest.is_dir() and disk.is_file()
if vmx.exists() or (dest / efi.name).exists():
    raise SystemExit('refusing to overwrite runtime profile')
with disk.open('rb') as stream:
    header = stream.read(8192)
assert b'parentCID=ffffffff' in header and b'parentFileNameHint' not in header
values = {}
for line in source.read_text().splitlines():
    match = re.fullmatch(r'\s*([^=]+?)\s*=\s*"(.*)"\s*', line)
    if match:
        values[match[1].strip()] = match[2]
for key in list(values):
    if key.startswith(('uuid.', 'checkpoint.', 'numa.', 'ethernet0.generated', 'vm.lastPowerRequest',
            'vmxstats.', 'policy.', 'vc.', 'sata0:', 'serial0.', 'RemoteDisplay.vnc.', 'ide0:')) or key in (
            'nvram', 'extendedConfigFile', 'fileSearchPath', 'cleanShutdown', 'softPowerOff'):
        del values[key]
values.update({'displayName': 'ravynOS SMP startup contract 4 CPU isolated',
    'memsize': '8192', 'numvcpus': '4', 'cpuid.coresPerSocket': '4',
    'serial0.present': 'TRUE', 'serial0.fileType': 'pipe',
    'serial0.fileName': r'\\.\pipe\ravynos-smp-contract-4cpu',
    'serial0.pipe.endPoint': 'server', 'serial0.yieldOnMsrRead': 'TRUE',
    'serial0.tryNoRxLoss': 'FALSE', 'RemoteDisplay.vnc.enabled': 'TRUE',
    'RemoteDisplay.vnc.ip': '127.0.0.1', 'RemoteDisplay.vnc.port': '5934',
    'sata0:0.present': 'TRUE', 'sata0:0.fileName': efi.name, 'sata0:0.deviceType': 'disk',
    'sata0:1.present': 'TRUE', 'sata0:1.fileName': disk.name, 'sata0:1.deviceType': 'disk',
    'nvram': 'smp-start-contract-4cpu.nvram', 'uuid.action': 'create', 'msg.autoAnswer': 'TRUE'})
shutil.copy2(efi, dest / efi.name)
vmx.write_text(''.join(f'{key} = "{value}"\n' for key, value in values.items()))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
qemu = subprocess.run(['qemu-img', 'info', '--output=json', str(disk)], check=True,
    capture_output=True, text=True)
disk_info = json.loads(qemu.stdout)
assert 'backing-filename' not in disk_info
report = {'vmx': str(vmx), 'vmx_sha256_before_start': sha(vmx), 'source_vmx_sha256': sha(source),
    'efi_sha256': sha(dest / efi.name), 'root': disk_info, 'root_independent': True,
    'vcpus': 4, 'memory_mb': 8192, 'serial_pipe': values['serial0.fileName'],
    'vnc_port': 5934, 'runtime': 'UNTESTED'}
(root / 'logs/smp-start-contract-4cpu-profile.json').write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(root / 'logs/smp-start-contract-4cpu-profile.json', win / 'logs/smp-start-contract-4cpu-profile.json')
shutil.copy2(vmx, win / 'logs/smp-start-contract-4cpu-before.vmx')
commands = ['/bin/echo SMP-START-CONTRACT-4CPU-BEGIN', '/usr/bin/uname -a',
    '/usr/sbin/sysctl hw.ncpu hw.activecpu hw.logicalcpu hw.logicalcpu_max hw.physicalcpu hw.physicalcpu_max kern.max_task_pmem',
    '/usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0',
    '/usr/bin/pmset -g custom',
    '/usr/sbin/ioreg -r -c ACPICPU -l | /usr/bin/grep -E "IOCPUNumber|IOCPUState|apic-id|processor-id|cpu-number"']
commands += json.loads((root / 'logs/smp-acceptance-upload.json').read_text())
commands += ['/tmp/smp-acceptance; /bin/echo SMP_PROBE_EXIT=$?',
    '/bin/ps -axo pid,comm | /usr/bin/grep -E "WindowServer|loginwindow|Finder|Dock"',
    '/bin/echo SMP-START-CONTRACT-4CPU-PROBES-DONE']
(win / 'logs/smp-start-contract-4cpu-probes.json').write_text(json.dumps(commands, indent=2) + '\n')
print(json.dumps(report, indent=2))
