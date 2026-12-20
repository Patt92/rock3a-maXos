from pathlib import Path
import subprocess,json,hashlib,shutil
r=Path('/mnt/build/ravynOS');a=r/'arm64';w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');kernel='a873dec78e8bd50f01a5692fa29ab3b3b717b588efb46d3b0075d15779895d4b'
# Preserve final build evidence and regenerate the actual reviewed patch.
shutil.copy2(a/'logs/kernel-build.log',a/'logs/kernel-build-function-auth.log')
with (a/'docs/arm-pthread-function-auth.patch').open('w') as f:
 for before,name in [('machine_task-before-function-auth.c','machine_task.c'),('status-before-function-auth.c','status.c')]:
  f.write(subprocess.run(['diff','-u',str(a/'build/source-before'/before),str(r/'src/ravynos/Kernel/xnu/osfmk/arm64'/name)],capture_output=True,text=True).stdout)
p=a/'tools/add-pthread-function-auth.py';p.write_text(p.read_text().replace('autia %0, xzr','autiza %0'))
shutil.copy2(a/'images/arm-bigsur-launchd-03/kernel.arm64.unstripped',a/'images/arm-bigsur-launchd-11/kernel.arm64.unstripped')
inputs=json.loads((a/'images/arm-bigsur-launchd-11/inputs.json').read_text());assert inputs['kernel_sha256']==kernel
for run in ['arm-bigsur-launchd-08','arm-bigsur-launchd-09-cold-b','arm-bigsur-launchd-10','arm-bigsur-launchd-11']:
 s=(a/'logs'/(run+'-miniuart.raw')).read_text();assert 'Early boot complete. Continuing system boot.' in s and 'all tests PASSED' in s and 'panic(' not in s
assert json.loads((a/'logs/arm-interactive-function-auth-01.json').read_text())['status'].startswith('PASS ')
s=(a/'logs/arm-pthread-auth-test-01-miniuart.raw').read_text();assert 'RAVYN PTHREAD AUTH: signed entry runs; tampered entry child SIGSEGV; PID1 survives' in s and 'panic(' not in s
# Independently read final-root Apple files back from HFS, preserving all source images.
t=str(a/'build/libdmg-hfsplus/hfs/hfsplus');scratch=a/'build/launchd-final-readback';scratch.mkdir(exist_ok=True);rows=[]
paths=['sbin/launchd','usr/lib/dyld','System/Library/dyld/dyld_shared_cache_arm64e','bin/bash','bin/echo','bin/ls','bin/launchctl','bin/sleep','usr/libexec/taskgated','sbin/fsck','sbin/mount','usr/libexec/cc_fips_test']
for name in paths:
 candidates=[a/'build/bigsur-base'/name,a/'build/bigsur-boot-tasks'/name,a/'build/bigsur-launchd-probe'/name];src=next(p for p in candidates if p.exists());out=scratch/Path(name).name
 subprocess.run([t,str(a/'images/bigsur-launchd-jobs-03.hfs'),'extract','/'+name,str(out)],check=True,stdout=subprocess.DEVNULL)
 expected=hashlib.file_digest(src.open('rb'),'sha256').hexdigest();actual=hashlib.file_digest(out.open('rb'),'sha256').hexdigest();assert actual==expected,name;rows.append({'path':'/'+name,'sha256':actual,'matches_apple_source':True})
report={'status':'real Apple launchd early boot accepted; service bootstrap incomplete','kernel_sha256':kernel,'profile':'arm-bigsur-launchd-11','scope':'neoverse-v1 PAuth reference CPU, partial Pi5-core board, one Darwin CPU; no physical Pi5 or GUI acceptance','early_boot_cold_runs':['arm-bigsur-launchd-08','arm-bigsur-launchd-09-cold-b','arm-bigsur-launchd-10','arm-bigsur-launchd-11'],'apple_userspace_fips_post':'all tests PASSED; not certification of kernel provider','interactive_regression':'arm-interactive-function-auth-01','pthread_auth_positive_negative':'arm-pthread-auth-test-01; valid signed thread executes, tampered entry child SIGSEGV, diagnostic PID1 survives','next_failure':'launchctl bootstrap and print return 141, Reentrancy avoided; automatic daemon load and task-access server unresolved','final_root_apple_readbacks':rows,'x64_changed':False};(a/'logs/bigsur-launchd-early-acceptance.json').write_text(json.dumps(report,indent=2))
text='''

## Apple ARM launchd early boot and authenticated pthread checkpoint - 2026-10-29

Real Apple launchd now reaches Early boot complete. Continuing system boot. on four separate cold runs: launchd08,09-cold-b,10,11. Genuine Apple cc_fips_test reports all userspace POSTs passed, including integrity, HMAC, AES, RSA, EC, KDF and DRBG checks. This does not certify our limited kernel provider or complete an OS/GUI boot.

Fixed machine_thread_function_pointers_convert_from_user for the opt-in BCM ARM64e reference: plain ARM64 compilation previously omitted authentication of signed pthread/workqueue entry arguments. A hardware AUTIZA helper uses target-task IA keys with IRQ-safe save/restore; failed authentication poison remains. Real launchd's workqueue thread now starts. Independent raw syscall test arm-pthread-auth-test-01 proves a valid signed entry runs, a tampered registered entry makes only its child SIGSEGV, and diagnostic PID1 keeps ticking. Current-kernel interactive Apple Bash regression arm-interactive-function-auth-01 also passes commands, exit0 and post-exit PID1 tick.

Added original Apple fsck/mount/HFS helpers and cc_fips_test to isolated roots. Original nonjournaled scratch root correctly rejected freeze; rebuilt with real8MiB HFS journal. Bulk HFS copy lost executable bits; dyld and filesystem helper bits restored, generator corrected. Journaled roots now pass fsck and both mount phases. Original Apple binaries/cache remain unpatched; twelve final-root program/cache readback hashes match source. Matching current symbols preserved in launchd03 and11 profiles. Kernel a873dec78e8bd50f01a5692fa29ab3b3b717b588efb46d3b0075d15779895d4b.

Next concrete gate is service bootstrap/IPC. RunAtLoad diagnostic plists do not start automatically, and Apple launchd warns no task-access server configured despite adding the actual taskgated program/plist and /etc,/var links. Temporary diagnostic rc.server launches unmodified Apple launchctl after early boot: bootstrap returns141; print system/job returns141 Reentrancy avoided. Cause is not yet established; do not describe service supervision as working. No bypass added. Optional tasks remain absent, Sandbox root translation returns103, kern.osreleasetype absent, APFS paths unsupported. Only reference neoverse-v1 PAuth CPU, one Darwin CPU, partial Pi5-core peripheral model; no A76 arm64e, physical Pi5, SMP or GUI acceptance. X64 unchanged. Evidence ARM-LAUNCHD.md and logs/bigsur-launchd-early-acceptance.json. Overall goal incomplete.
'''
with (r/'NOTES.md').open('a') as f:f.write(text)
with (r/'PLAN.md').open('a') as f:f.write('\n\n## ARM next gate - 2026-10-29\n\nReal Apple launchd early boot now passes on four cold reference boots; genuine Apple userspace FIPS POST passes. Signed pthread argument conversion has positive/negative child acceptance; interactive shell regression passes. Next: resolve launchctl bootstrap/print error141 Reentrancy avoided and automatic daemon/task-access setup, then demonstrate actual service supervision and an interactive launchd-managed shell. Preserve native Pi5/PAuth, SMP/peripheral and GUI gates separately. Overall goal incomplete.\n')
doc='''# Apple ARM launchd checkpoint

2026-10-29. Genuine Big Sur 11.6 /20G165 launchd runs as PID1 on the custom Darwin19.6 ARM64 kernel. Four cold reference boots reach `Early boot complete. Continuing system boot.` Apple userspace crypto POSTs pass. Service bootstrap is still incomplete.

## What changed

* Enabled the actual audit subsystem in the BCM board configuration and regenerated stale derived feature headers. This clears setaudit_addr ENOSYS without a success stub.
* Implemented hardware authentication for pthread registration function arguments in the opt-in plain-ARM64 kernel reference path. AUTIZA uses task IA keys, retains failure poison, and restores prior hardware keys/control with IRQs masked.
* Added genuine Apple boot-task executables from the same BaseSystem. A journaled HFS scratch root supports the existing real freeze operation. Preserved executable modes for dyld and filesystem helpers.
* Apple fsck and both mount phases complete; cc_fips_test reports all userspace tests passed. This is not a FIPS certification of the kernel provider.

## Evidence

Kernel SHA256: `a873dec78e8bd50f01a5692fa29ab3b3b717b588efb46d3b0075d15779895d4b`.

Current review profile: `images/arm-bigsur-launchd-11`, with matching unstripped symbols. The source patch is `docs/arm-pthread-function-auth.patch`; audit patch `docs/arm-enable-real-audit.patch`. Full build output is `logs/kernel-build-function-auth.log`.

`logs/bigsur-launchd-early-acceptance.json` records four early-boot cold runs and final HFS readback hashes for twelve Apple programs/cache. `arm-interactive-function-auth-01` passes actual serial commands and post-exit PID1 survival. `arm-pthread-auth-test-01` uses raw registration/create syscalls: valid signed thread executes, tampered signed entry causes child SIGSEGV, PID1 keeps ticking.

## Current failure

Automatic diagnostic LaunchDaemons do not run. Adding genuine taskgated and its plist plus normal /etc and /var links did not resolve the missing task-access server. A clearly diagnostic rc.server invokes original Apple launchctl after boot: `bootstrap` returns141; `print system` and job print report141, `Reentrancy avoided`. The cause remains under investigation. Actual daemon supervision and a launchd-managed interactive shell are not accepted yet.

The root is deliberately incomplete. Optional boot tasks are missing; Sandbox root translation returns103; kern.osreleasetype is absent; APFS split-volume operations are unsupported. A userspace early-boot banner is not a full macOS boot.

## Reproduce

From `/mnt/build/ravynOS`:

```sh
python3 arm64/tools/run-pi3-probe.py --name NEW-UNIQUE-NAME --image-dir /mnt/build/ravynOS/arm64/images/arm-bigsur-launchd-11 --handoff handoff.img --boot-args boot-args.bin --seconds 25 --quiet-trace
```

Harness exit0 means capture completion; examine the raw log. Every probe owns/stops only its QEMU process. Quiet trace omits the every-exception stream that otherwise hits the trace-size cap during userspace.

## Scope

QEMU neoverse-v1 provides real PAuth instructions. The partial Pi5-core board exposes8GiB and four CPUs; Darwin currently uses one. This is not Cortex-A76 arm64e compatibility, full Pi5 emulation, physical Pi5 boot, SMP or GUI acceptance. X64 VMware checkpoints remain unchanged. Apple download provenance remains in ARM-BIGSUR.md.
'''
(a/'ARM-LAUNCHD.md').write_text(doc)
with (a/'ARM-BIGSUR.md').open('a') as f:f.write('\n\n## 2026-10-29 update\n\nInteractive Apple Bash now passes real serial dialogue. Genuine Apple launchd passes early boot after real audit enablement, signed pthread argument authentication and journaled boot-task root completion. Full service bootstrap remains blocked on launchctl error141. See ARM-LAUNCHD.md and logs/bigsur-launchd-early-acceptance.json for current evidence and limitations.\n')
for p in [r/'NOTES.md',r/'PLAN.md',a/'ARM-LAUNCHD.md',a/'ARM-BIGSUR.md']+list((a/'tools').glob('*.py'))+list((a/'docs').glob('*.patch')):
 target=w/p.relative_to(r);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
for name in ['bigsur-launchd-early-acceptance.json','arm-interactive-function-auth-01.json','arm-interactive-function-auth-01-serial.raw','arm-pthread-auth-test-01.json','arm-pthread-auth-test-01-miniuart.raw','arm-bigsur-launchd-08.json','arm-bigsur-launchd-08-miniuart.raw','arm-bigsur-launchd-11.json','arm-bigsur-launchd-11-miniuart.raw']:
 p=a/'logs'/name;shutil.copy2(p,w/'arm64/logs'/name)
print('Checkpoint saved; twelve original Apple program/cache readbacks match; acceptance assertions pass.')