#!/usr/bin/env python3
"""Record the isolated 2026-10-20 SMP runtime audit without changing images."""
from pathlib import Path
import hashlib
import json
import re
import shutil

root = Path('/mnt/build/ravynOS')
windows = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
for pattern in ('smp-audit-*', 'smp-commpage-order-2cpu*', 'smp-2cpu-acceptance*'):
    for path in (windows / 'logs').glob(pattern):
        if path.is_file():
            shutil.copy2(path, root / 'logs' / path.name)
evidence = {}
for cpus, name in ((2, 'smp-audit-2cpu-repeat.log'), (4, 'smp-audit-4cpu.log'),
    (8, 'smp-audit-8cpu.log'), (8, 'smp-audit-8cpu-after-reboot.log')):
    path = root / 'logs' / name
    data = path.read_text(errors='replace').replace('\r', '')
    rows = [dict(zip(('logical', 'samples', 'user_ticks_delta', 'system_ticks_delta'), map(int, match)))
        for match in re.findall(r'SMP-CPU logical=(\d+) samples=(\d+) user_ticks_delta=(\d+) system_ticks_delta=(\d+)', data)]
    assert len(rows) == cpus and all(row['samples'] > 0 and row['user_ticks_delta'] > 0 for row in rows), name
    assert 'SMP-ACCEPTANCE PASS invalid_cpu_samples=0' in data, name
    evidence[name] = dict(vcpus=cpus, per_cpu=rows,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest())
files = ['images/services-smp-commpage-order.vmdk', 'images/kernelcache-smp-commpage-order-fat',
    'build/kernel-smp-commpage-diagnostic-unstripped', 'build/smp-acceptance',
    'tools/smp-acceptance.c', 'patches/smp-machine-registration.patch', 'logs/smp-patch-provenance.json']
hashes = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}
for path in (root / 'logs').glob('smp-audit-*'):
    if path.is_file():
        hashes['logs/' + path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
record = dict(date='2026-10-20', vm='vmware/apple-services-smp-test2/apple-services-smp-test2.vmx',
    memory_mb=4096, topology='one socket, 2/4/8 cores; numvcpus equals coresPerSocket',
    results=evidence, hashes=hashes,
    limitations=['Eight-vCPU first boot: WindowServer SIGABRT in CGXMappedDisplayStart after IOFramebufferOpen 0xe00002c7; later exclusive-access errors 0xe00002c5.',
        'Eight-vCPU desktop/CotEditor edit persisted after native reboot; startup reliability and long-duration stress remain unaccepted.',
        'One native eight-vCPU reboot and immediate per-CPU retest passed; repeated per-configuration reboot acceptance remains open.'])
(root / 'logs/smp-runtime-audit-20261020.json').write_text(json.dumps(record, indent=2) + '\n')
table = []
for name, item in evidence.items():
    users = ', '.join(str(row['user_ticks_delta']) for row in item['per_cpu'])
    table.append(f"| {item['vcpus']} | {users} | PASS | `{name}` |")
intro = '''# SMP diagnosis and runtime evidence

**Current experimental result (2026-10-20):** real per-CPU userspace execution passes on 2, 4 and 8 vCPUs. All three counts have functional Catalina desktop/CotEditor evidence. Eight vCPUs reached the functional desktop after a native reboot, but its first boot had a WindowServer/framebuffer failure; reliable eight-vCPU startup is not accepted. The preserved known-good baseline remains the separate one-vCPU profile.

## Verified registration/commpage ordering defect

The old two-phase registration still called `ACPICPU::startCommon()` while preparing each service. Its interrupt-controller initialization calls `ml_init_max_cpus()`, releasing the thread waiting in `ml_get_max_cpus()` before machine registration fills `logical_cpu_max` and `physical_cpu_max`. The failing diagnostic logs `max=2 logical_max=1 physical_max=1`; the corrected ordering logs `max=2 logical_max=2 physical_max=2` before AP startup. `active=1` during commpage construction is expected; the runtime probe later reads all configured CPUs active.

The preserved libdispatch disassembly (`logs/smp-libdispatch-allocator-rea.json`) uses SIDT's logical CPU index and a 2-MiB stride into a per-CPU allocator. The captured failing instruction reads eight bytes beyond a single 2-MiB region on CPU 1. This connects the early one-CPU commpage value to the allocator fault. The fix registers every machine CPU before publishing controller/discovery completion, then installs interrupt callbacks and starts APs. It preserves ACPI UID, LAPIC ID and XNU logical number separately and retains the already-verified AP long-mode transition.

## Runtime CPU matrix

`tools/smp-acceptance.c` compares sysctl and commpage counts, runs twice as many pthread workers as configured CPUs for eight seconds, samples SIDT logical IDs, and compares native `host_processor_info(PROCESSOR_CPU_LOAD_INFO)` user/system ticks before and after. XNU `mp_desc.c` encodes the logical CPU in the low 12 bits of the IDT limit. PASS requires samples and increasing user ticks on every configured CPU, all ABI counts equal, and zero invalid CPU samples. The test records real scheduler execution rather than registry objects alone; it is a short acceptance test, not a long stress test.

| vCPUs | User tick deltas by logical CPU | Result | Serial evidence |
|---|---|---|---|
''' + '\n'.join(table) + '''

- Two CPUs: the older `smp-2cpu-acceptance.log` independently passes (user ticks 782/783). The saved desktop, CotEditor and native sudo-shutdown artifacts are `logs/smp-commpage-order-2cpu-*`; the transcript ends with HFS unmount, `done`, `CPU halted`. A fresh cold boot passed again, then `smp-audit-2cpu-repeat-shutdown.log` independently records a clean native halt.
- Four CPUs: `smp-audit-4cpu-login.png`, `smp-audit-4cpu-desktop.png` and `smp-audit-4cpu-coteditor-save.png` show the normal login, desktop, and editor. Native file read in `smp-audit-4cpu-save-shutdown.log` confirms the typed `smp 4 cpu verified` text was saved; its SHA-256 is `063e64fd5630ab8b8bb5bc643990cc991c10ef59db8f0bd130003b9eb913cb0a`. That log ends with HFS unmount, `done`, `CPU halted`.
- Eight CPUs: all CPU counts and per-CPU execution pass on cold boot and again after native reboot. The first boot rendered a login window transiently but WindowServer then aborted. Its actual Catalina report (`smp-audit-8cpu-windowserver-crash.log`) identifies `CGXMappedDisplayStart` asserting after `IOFramebufferOpen` returned `0xe00002c7`; later serial output shows exclusive-access failures `0xe00002c5`. This is a graphics/service failure, not the old PID 1 allocator panic. No causal claim about CPU count versus startup timing is established. The native reboot log contains HFS unmount, `done`, `MACH Reboot`, the next EFI/XNU boot and root mount; `smp-audit-8cpu-after-reboot.log` proves the next userspace boot and PASS on all eight CPUs. After that reboot, normal login reached Finder/Dock and CotEditor (`smp-audit-8cpu-desktop-wait.png`). `smp-audit-8cpu-final-save-shutdown.log` reads back the GUI-typed `smp 8 cpu verified` text, SHA-256 `f6ac903dfd4454ed2014fad85879a0a25713099419bf4651d6841dfd203f33ff`, and ends with native HFS unmount, `done`, `CPU halted`. The scratch text also contains control bytes from the test helper's wrong modifier mapping: vncdotool uses `super`, not `meta`, for the guest Command key. The readable typed edit persisted; clean shortcut handling is not claimed by this attempt.

The VM used stock VMware, 4096 MiB, one virtual socket with 2/4/8 cores, the same boot EFI image and the same private Catalina COW disk chain. Only the isolated test2 VM was operated; the baseline VM, snapshot parents and unrelated AuraDE VMs were preserved. The VMX backups ending `.pre-4cpu-audit`, `.pre-8cpu-audit` and `.post-8cpu-audit` preserve the tested topology transitions. After the eight-CPU native halt, test2 was stopped and its powered-off VMX restored to four CPUs. `smp-audit-final-vmrun.txt` shows only the pre-existing AuraDE user-test VM running. Earlier incomplete two-CPU reboot output is not counted as a successful reboot. Other socket layouts, sparse/high LAPIC IDs, CPU hotplug and more than eight vCPUs remain untested.

## Reproducible patch and artifacts

- `patches/smp-machine-registration.patch` is a five-file SMP-only diff against upstream `60aa4ff4b16a54ef8cc1a9ea656b8a827b3419b7` plus the existing `patches/ravynos-drivers-build.patch` (SHA-256 `83adf3785029a1d8e05f726f65c5872aaa89a0fe7b9754f17ee3cb2b02d68180`). It excludes unrelated driver, RTC and user-trap diagnostic edits. Patch SHA-256: `108217e5ade8b1cffdf0e5c94c85b0da9219a517fa3a9d3d0d6d61a296d4cd0d`.
- `tools/export-smp-patch.py` reconstructs that pinned base in a new scratch directory, runs `git apply --check`, applies the patch and verifies all five resulting source files byte-for-byte against the tested checkout. Replay passed; base/target hashes are in `logs/smp-patch-provenance.json`. Source `git diff --check` passed.
- EFI image: `images/services-smp-commpage-order.vmdk`, SHA-256 `bf4ff78c59c3b6e12bdd43bb5f8384dada13afcbc13d06cdc37a5cefbf9464db`. The test2 Windows copy matches. Cache: `images/kernelcache-smp-commpage-order-fat`, SHA-256 `54ddd84d0661cfb076ee05e751a27396695f5889444b147d391b49c6e2a09343`. Kernel: `build/kernel-smp-commpage-diagnostic-unstripped`, SHA-256 `e2e31946508db43aa1212ec4f306c740c27d8981fa1bd9a51e79e8aa506c2c7b`.
- The existing kext build, kernel build, verified prelink and GPT/FAT/VMDK checks are preserved in `logs/kext-smp-commpage-order-build.log`, `kernel-smp-commpage-diagnostic.log`, `kernelcache-smp-commpage-order{,-build,-command}.txt`/`.log`, and `services-smp-commpage-order-build.log`. The cache build tool uses historical success status 1; the subsequent verifier confirmed the cache bytes/hash. The original image build manifest says `UNTESTED` because it was written before boot; current runtime evidence is recorded separately in `logs/smp-runtime-audit-20261020.json`.
- Probe binary: `build/smp-acceptance`, SHA-256 `43ed794c20550c88cb1bb6601a5c0e044309dc624ba8236898f08446f72b5386`; source SHA-256 `e10377dd85fc4b1e62bb6a9e8c6280fa61139380b653587c8075d10ce9ad4654`. Build command and upload payload are preserved in `logs/smp-acceptance-build.json` and `smp-acceptance-upload.json`.

Next gate: isolate eight-CPU framebuffer ownership/startup failure, repeat native reboot and GUI regression at each accepted CPU count, and run longer CPU/storage workloads. Do not promote this diagnostic image over the known-good baseline or claim all-core desktop reliability from the short scheduler test.

## Historical diagnosis (superseded by the verified matrix above)

The following sections preserve the earlier failures and investigation chronology. Their status and proposed next gates describe the old images, not the current corrected diagnostic image.

'''
doc = root / 'SMP-DIAGNOSIS.md'
old = doc.read_text()
if '## Historical diagnosis (superseded by the verified matrix above)' in old:
    old = old.split('## Historical diagnosis (superseded by the verified matrix above)', 1)[1]
    old = old.split('## Latest controlled CPU-count comparison', 1)[1]
    old = '## Latest controlled CPU-count comparison' + old
else:
    old = '## Latest controlled CPU-count comparison' + old.split('## Latest controlled CPU-count comparison', 1)[1]
doc.write_text(intro + old)
plan_path = root / 'PLAN.md'
plan = plan_path.read_text()
plan = re.sub(r'^5\. Bring up real SMP:.*$',
    '5. Real SMP now passes sysctl/commpage checks and real per-CPU user execution on 2, 4 and 8 vCPUs in the isolated stock-VMware diagnostic clone. All three counts have functional Catalina desktop/CotEditor edit persistence and clean native halt evidence. Eight CPUs passed again after a native reboot and reached the desktop on that retry, but its first boot had a WindowServer framebuffer-open failure; reliable eight-CPU startup is not accepted. Preserve the separate one-CPU known-good profile. Repeat per-configuration reboot/GUI/storage regression and investigate framebuffer ownership before promotion. See SMP-DIAGNOSIS.md and logs/smp-runtime-audit-20261020.json.', plan, flags=re.M)
phase5 = '## Phase 5 — Alternative desktop with macOS apps [DEAD LAST]'
if 'ALTERNATIVE-DESKTOP.md' not in plan:
    plan = plan.replace(phase5, phase5 + '\n\nCurrent official-source feasibility findings and the acceptance gate are in `ALTERNATIVE-DESKTOP.md`.')
plan_path.write_text(plan)
notes_path = root / 'NOTES.md'
notes = notes_path.read_text()
heading = '## 2026-10-20 — SMP registration ordering and 2/4/8-vCPU audit'
if heading not in notes:
    notes += '\n\n' + heading + '''

- Audited actual artifacts rather than carrying forward stale SMP-unverified docs. Failing commpage diagnostic published logical/physical max=1 before AP registration; the corrected ACPI order registers every machine CPU before `startCommon()` releases `ml_get_max_cpus()`. The earlier captured libdispatch instruction uses the CPU index to access a 2-MiB per-CPU allocator region, consistent with the one-region allocation fault on CPU 1. Diagnostic source and prior fault evidence are retained.
- Fresh 2-vCPU cold boot and 4/8-vCPU runs passed the native scheduler/commpage probe on every CPU. User tick deltas: 2=[644,638]; 4=[683,682,682,672]; 8=[635,624,744,688,773,673,712,639]. Eight CPUs passed again after a native reboot: [671,614,614,721,721,703,699,671]. All runs had nonzero samples per CPU and zero invalid indices; no fake count-only acceptance.
- Verified earlier 2-vCPU Finder/CotEditor and native sudo-shutdown evidence. Fresh 2-vCPU shutdown and functional 4-vCPU login/desktop/CotEditor edit/save both ended with native HFS unmount/done/CPU halted. The native file read retained typed `smp 4 cpu verified`; saved-file SHA-256 063e64fd5630ab8b8bb5bc643990cc991c10ef59db8f0bd130003b9eb913cb0a.
- Eight-vCPU first boot did not pass desktop acceptance: WindowServer SIGABRT after IOFramebufferOpen 0xe00002c7 / CGXMappedDisplayStart assertion, later exclusive-access 0xe00002c5. Native reboot unmounted HFS, logged MACH Reboot and reached the next userspace boot, where all eight CPUs passed again. Normal login on that retry then reached Finder/Dock/CotEditor; native read confirmed the typed `smp 8 cpu verified` text persisted (SHA-256 f6ac903dfd4454ed2014fad85879a0a25713099419bf4651d6841dfd203f33ff), followed by clean native unmount/done/CPU halted. The helper's `meta` modifier inserted control bytes; guest Command shortcuts require vncdotool `super`. Reliable eight-CPU graphics startup and the timing-versus-CPU-count cause remain open.
- Exported five-file patches/smp-machine-registration.patch against upstream 60aa4ff4 plus pinned pre-SMP driver patch; SHA-256 108217e5ade8b1cffdf0e5c94c85b0da9219a517fa3a9d3d0d6d61a296d4cd0d. `tools/export-smp-patch.py` passed apply-check and byte-identical source replay. Full provenance: logs/smp-patch-provenance.json. EFI bf4ff78c59c3b6e12bdd43bb5f8384dada13afcbc13d06cdc37a5cefbf9464db; cache 54ddd84d0661cfb076ee05e751a27396695f5889444b147d391b49c6e2a09343. Known-good images and snapshot parents were not replaced; only isolated test2 VM was operated.
- SMP-DIAGNOSIS.md and PLAN.md now separate real per-CPU progress from eight-CPU GUI startup reliability; hashes and per-CPU evidence are in logs/smp-runtime-audit-20261020.json. Test2 was stopped only after CPU halted, its powered-off VMX restored to four CPUs, and final vmrun list contains only the pre-existing AuraDE user-test VM. Overall goal remains active. Phase 5 retains dead-last priority and links ALTERNATIVE-DESKTOP.md.
'''
notes_path.write_text(notes)
for name in ('SMP-DIAGNOSIS.md', 'PLAN.md', 'NOTES.md'):
    shutil.copy2(root / name, windows / name)
for name in ('smp-runtime-audit-20261020.json', 'smp-patch-provenance.json'):
    shutil.copy2(root / 'logs' / name, windows / 'logs' / name)
shutil.copy2(root / 'patches/smp-machine-registration.patch', windows / 'patches/smp-machine-registration.patch')
print(json.dumps({'runtime_audit': str(root / 'logs/smp-runtime-audit-20261020.json'), 'tests': list(evidence), 'hashes': hashes}, indent=2))
