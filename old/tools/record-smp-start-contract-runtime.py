#!/usr/bin/env python3
"""Assert bounded native SMP evidence and preserve its exact artifact identity."""
from pathlib import Path
import hashlib
import json
import re
import shutil

root = Path('/mnt/build/ravynOS')
win = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
for path in (win / 'logs').glob('smp-start-contract-*'):
    if path.is_file():
        shutil.copy2(path, root / 'logs' / path.name)
    elif path.is_dir() and path.name.endswith('-state'):
        shutil.copytree(path, root / 'logs' / path.name, dirs_exist_ok=True)
read = lambda name: (root / 'logs' / name).read_text(errors='replace').replace('\r', '')
boot = read('smp-start-contract-4cpu-boot-probes.log')
retry = read('smp-start-contract-4cpu-retry-probe-halt.log')
first = read('smp-start-contract-4cpu-probe-halt.log')
after = read('smp-start-contract-vmrun-after.txt')
rows = [dict(zip(('logical', 'samples', 'user_ticks_delta', 'system_ticks_delta'), map(int, match)))
    for match in re.findall(r'^SMP-CPU logical=(\d+) samples=(\d+) user_ticks_delta=(\d+) system_ticks_delta=(\d+)', retry, re.M)]
abi = re.search(r'^SMP-ABI expected=(\d+) ncpu=(\d+) logical_max=(\d+) physical_max=(\d+) active=(\d+) commpage_logical=(\d+) commpage_physical=(\d+) commpage_active=(\d+)', retry, re.M)
numbers = set(map(int, re.findall(r'"IOCPUNumber" = (\d+)', boot)))
checks = {
    'bsp_bound': 'BSP APIC ID 0 bound on boot context' in boot,
    'all_four_registry_numbers': numbers == {0, 1, 2, 3},
    'all_four_registry_running': boot.count('"IOCPUState" = "Running"') == 4,
    'first_transfer_binary_md5': '181bfca4e0a1c656dbf20e9f3ed57d53' in first,
    'retry_native_probe_binary_md5': '181bfca4e0a1c656dbf20e9f3ed57d53' in retry,
    'native_sysctl_counts_four': all(re.search(r'^' + name + r':\s*4$', boot, re.M)
        for name in ('hw.ncpu', 'hw.activecpu', 'hw.logicalcpu_max', 'hw.physicalcpu_max')),
    'all_native_abi_counts_four': bool(abi and all(int(v) == 4 for v in abi.groups())),
    'all_four_execute': len(rows) == 4 and {r['logical'] for r in rows} == {0, 1, 2, 3}
        and all(r['samples'] > 0 and r['user_ticks_delta'] > 0 for r in rows),
    'probe_pass_invalid_samples_zero': 'SMP-ACCEPTANCE PASS invalid_cpu_samples=0' in retry,
    'probe_exit_zero': bool(re.search(r'^SMP_PROBE_EXIT=0$', retry, re.M)),
    'first_clean_native_halt': all(s in first for s in ('hfs: unmount initiated', '\ndone\n', 'CPU halted')),
    'retry_clean_native_halt': all(s in retry for s in ('hfs: unmount initiated', '\ndone\n', 'CPU halted')),
    'only_preserved_baseline_running': 'Total running VMs: 1' in after
        and 'shared-window-catalina-test\\shared-window-catalina-test.vmx' in after
        and 'smp-start-contract-4cpu.vmx' not in after,
}
files = {
    'kernel': root / 'build/kernel-smp-start-contract-unstripped',
    'acpi': root / 'build/smp-start-contract/RavynACPIPlatform.kext/Contents/MacOS/RavynACPIPlatform',
    'fat_cache': root / 'images/kernelcache-smp-start-contract-fat',
    'efi': root / 'images/services-smp-start-contract.vmdk',
    'vm_efi': win / 'vmware/smp-start-contract-4cpu/services-smp-start-contract.vmdk',
    'native_probe': root / 'build/smp-acceptance',
}
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
hashes = {name: sha(path) for name, path in files.items()}
checks['exact_kernel'] = hashes['kernel'] == '81097bc03f07deeb63e98d38b547a659c69cdab97216608469cf86f40678c54a'
checks['exact_acpi'] = hashes['acpi'] == '50dbf443b32a0e37f8782f5b3cbd0a9bc9a54506b547a73c0d0a04e709bffd04'
checks['exact_efi'] = hashes['efi'] == hashes['vm_efi'] == '205e4898f0d3b47b43c8db7d5dc83f72c8552c621d1ebe85198bb19a1598c176'
evidence = {str(p.relative_to(root)): sha(p) for p in (root / 'logs').glob('smp-start-contract-*')
    if p.is_file() and p.name not in ('smp-start-contract-runtime.json', 'smp-start-contract-runtime-check.log')}
report = {'scope': 'Isolated stock VMware four-vCPU native boot/registration/topology and clean halts. Per-CPU execution gate remains incomplete after setup failures; no desktop acceptance.',
    'passed': all(checks.values()), 'checks': checks, 'vcpus': 4, 'memory_mb': 8192,
    'per_cpu': rows, 'hashes': hashes, 'evidence': evidence,
    'limitations': ['First probe invocation omitted required expected-count argument and exited 2 before testing; retained, then corrected on the next cold boot.',
        'The corrected invocation found /tmp/smp-acceptance absent after reboot; guest MD5 failed and program invocation exited 127. No CPU worker/tick test executed.',
        'Boot chatter stalled first long-line upload; only the exact local collector was stopped, guest Ctrl-C recovered the native shell and a shorter upload succeeded.',
        'No eight-CPU run, long stress or GUI interaction acceptance; captured VNC retained the boot framebuffer while native WindowServer/loginwindow processes were present.',
        'S3 sleep/resume remains unsupported; automatic sleep was disabled and verified in the first boot.']}
output = root / 'logs/smp-start-contract-runtime.json'
output.write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(output, win / 'logs' / output.name)
print(json.dumps({key: value for key, value in report.items() if key != 'evidence'}, indent=2))
assert report['passed'], 'native evidence gate failed'
