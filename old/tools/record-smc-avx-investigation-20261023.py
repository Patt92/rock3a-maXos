from pathlib import Path
import hashlib, json, re, shutil, subprocess
r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
names = ['monterey-iosurface302-smc-20261023-n', 'monterey-iosurface302-smc-acpi-20261023-o', 'monterey-iosurface302-smc-noavx-20261023-p', 'monterey-iosurface302-sse2-20261023-q', 'monterey-iosurface302-sse2-late-20261023-r', 'monterey-iosurface302-safegraphics-20261023-s']
report = {'accepted_cpu_policy': 'Normal AVX/AVX2-capable policy, unchanged from verified IOSurface M/O kernel', 'kernel_sha256': '5717decd3603c4a4231ba5b14b7416a58a323fcc829de8629553e7e69301329b', 'cache_sha256': '523f6b19a8da7d67d1e43d0f62b7cad59e65e89aa6e37bd886c27e66507bad3b', 'runs': {}}
for name in names:
    entry = {}
    for p in sorted((w/'logs').glob(name+'*')):
        if p.is_file():
            shutil.copy2(p, r/'logs'/p.name)
            entry[p.name] = {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
    raw = w/'logs'/(name+'-serial.raw')
    if raw.exists():
        t = raw.read_text(errors='replace')
        entry['observations'] = {'dsmos_arrived': 'DSMOS has arrived' in t, 'surface_pass_count': t.count('IOSURFACE_NATIVE_PASS '), 'task_identity_pass_count': t.count('TASK_IDENTITY_NATIVE_PASS failures=0'), 'windowserver_sigsegv': len(re.findall('name=WindowServer signal=11 ',t)), 'launchd_sigill': 'name=launchd signal=4 ' in t, 'avx1_reported_1': 'hw.optional.avx1_0: 1' in t, 'avx2_reported_1': 'hw.optional.avx2_0: 1' in t, 'launchd_safe_boot': 'Safe boot.' in t}
    disk = w/'vmware/monterey-actual-root-cachepath'/('monterey-root-'+name+'.vmdk')
    if disk.exists():
        run = subprocess.run(['qemu-img','check',str(disk)],capture_output=True,text=True)
        entry['disk_check'] = {'exit':run.returncode, 'output':run.stdout+run.stderr}
    report['runs'][name] = entry
heading = '### 2026-10-23 — DSMOS protected-page gate fixed; reject AVX disabling and audit display/cache failures'
note = '''

'''+heading+'''

N's runtime rejected AppleSMC because the source combined ACPI family reports version 1 while genuine AppleSMC needs IOACPIFamily 1.4. O replaced that combined family with the existing split RavynACPIPlatform plus genuine Apple IOACPIFamily 1.4. The normal AVX-capable kernel is unchanged from M (5717decd...), with the repaired close-work graphics and unmodified Monterey IOSurface. Genuine AppleSMC/DSMOS and pinned Lilu/VirtualSMC now initialize: the serial capture says DSMOS has arrived. loginwindow gets past its prior protected-page pager wait. Both single-user and multiuser IOSurface and task-token probes pass again. This is a real resolved dependency/protected-code gate, not desktop acceptance.

O's first WindowServer failure is CoreDisplay _CGXOnlineEnabledHardwareDisplayDevices+166 (preferred 0x7ff80176be03), reading 0x10 through a NULL virtual-display device. Static REA shows _CGXExtendedDisplayStart enters when AirPlay compatibility is true; the predicate includes hw.optional.avx1_0 and the real server safe-mode flag. Extended-display setup calls IOAccelCreateAccelID/IOAccelCreateSurface without checking their results. No IOAccelerator is registered in this profile. This supports investigating the missing virtual-display/accelerator path, but does not independently prove every later fault has that cause. Evidence and full limitations are in logs/monterey-airplay-display-rea-20261023.json.

AVX disabling was an isolated diagnostic, never an accepted fix. P's VMware CPUID-mask configuration was rejected by the host ULM backend (0xc0350005); it never booted. The opt-in _fpu=sse2 Q kernel failed before useful serial output; after moving policy application behind raw CPU classification, R reached FXSAVE mode but launchd died with SIGILL before the probe/shell. The exact offending instruction remains unconfirmed. No SSE2 native-probe pass is claimed. The rejected source and patch are preserved; tools/restore-avx-default-20261023.py verified the entire two-file delta against the saved patch, then restored only those files to their pre-experiment snapshots. Every prior SMP/project change is preserved. No host Hyper-V/WSL settings were changed.

S uses Apple's actual -x safe-boot option with the original AVX-capable kernel/cache. Native single-user sysctls report AVX and AVX2 = 1; surface and identity probes pass. launchd confirms Safe boot. WindowServer still crashes and the framebuffer remains console text. The first S fault is in dynamic-loader code reading preferred 0x7ff881ffd6dc; that address falls WITHIN the genuine cache's __LINKEDIT read-only mapping, so describing that address alone as a bogus pointer would be incorrect. Its exact remote mapping/protection and loader operation need inspection. The diagnostic LaunchDaemons do not start under safe boot, so the queued multiuser status probe never ran; no claim is made from that unexecuted command.

N/O/P/Q/R/S are stopped; the preserved Catalina and Monterey U VMs were left untouched. Full serial/VNC artifacts and qemu checks are indexed in logs/monterey-smc-avx-investigation-20261023.json. A fresh normal-boot T uses the unchanged AVX-capable O cache to inspect the read-only cache/loader boundary and actual software graphics path. No Monterey login UI, keyboard/pointer acceptance, desktop or downloaded GUI app has been verified. The goal remains active. No subagents used.
'''
notes = r/'NOTES.md'
assert heading not in notes.read_text()
notes.write_text(notes.read_text()+note)
plan = r/'PLAN.md'
t = plan.read_text()
t, count = re.subn(r'^## Phase 3 .*$', '## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: native IOSurface/task tokens pass; framebuffer close recovery and DSMOS protected-code startup fixed. AVX retained; WindowServer virtual-display NULL and loader LINKEDIT faults under investigation. No Monterey desktop/app acceptance.]', t, count=1, flags=re.M)
assert count == 1
plan.write_text(t)
for p in [notes,plan]: shutil.copy2(p,w/p.name)
for base in [r,w]: (base/'logs/monterey-smc-avx-investigation-20261023.json').write_text(json.dumps(report,indent=2)+'\n')
shutil.copy2(w/'tools/record-smc-avx-investigation-20261023.py',r/'tools/record-smc-avx-investigation-20261023.py')
print(json.dumps({k:v.get('observations',{}) for k,v in report['runs'].items()},indent=2))
