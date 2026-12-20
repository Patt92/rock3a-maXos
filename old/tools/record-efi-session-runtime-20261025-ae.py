from pathlib import Path
import hashlib,json,re,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
logs=['monterey-native-efi-nvram-20261025-ae-serial.raw','monterey-native-efi-nvram-20261025-ae-cold-serial.raw','monterey-nvram-commit-proof-20261025-ae-serial.raw']
texts={x:(w/'logs'/x).read_bytes().decode(errors='replace').replace('\r','') for x in logs}
first,cold,proof=[texts[x] for x in logs]
assert 'NVRAM_LANGUAGE_SET_EXIT=0' in first
assert 'NVRAM_FIRMWARE_SYNC_EXIT=0' in cold
assert 'LOGIND_STALE_BOOT_MARKER_REMOVED' in cold
assert 'LFSMRegisterSessionOwner: exit: result = 0' in cold
assert 'LFSMRegisterSessionAgent: exit: result = 0' in cold
assert 'Could not create ram disk' in cold and 'hdik: attach failed: error 0xe00002c0' in cold
assert 'NVRAM_COLD_COMMITTED_READ_WITHOUT_WRITE' in proof and 'prev-lang:kbd\ten-US:0' in proof
assert 'AE_NVRAM_PERSISTENCE_VERIFIED' in proof and 'CPU halted' in proof
assert 'hw.optional.avx1_0: 1' in proof and 'hw.optional.avx2_0: 1' in proof
assert 'PID_FOR_TASK checks=23 failures=0 result=PASS' in cold
report={
 'profile':'monterey-native-efi-nvram-20261025-ae','kernel_sha256':'7a87213818091471833c30589f351459de8e6ecfeb63ebb1ab393e08ac5b8b0c','cache_sha256':'5cfa33cf7561f46fe04ad8b26a207f0325a99b2a1579b8067d408224674389cc','loader_sha256':'5ec4d859eb11c3b3e34d66e4491c4e0f30f4d5b4e1207d63f6ca2a86912407bd',
 'efi_runtime':'Original authenticated Catalina AppleEFIRuntime2.1 binds actual ACPIPlatformExpert through codeless metadata; no driver binary edits.',
 'nvram':'Original AppleEFINVRAM2.1 creates and owns options after new explicit loader native-efi-nvram=1 omits its old generic raw node. Default legacy loader behavior remains.',
 'native_firmware_write':'Initial nvram write/read passed but cold read failed. Disassembly proves ordinary Apple variables cache until sync. Genuine IONVRAM-SYNCNOW-PROPERTY request commits to EFI with attributes7. Native request returns0. Same VM then cleanly halted, host stopped and cold restarted. Read-only single-user request returns en-US:0 without rewrite; new boot UUID observed. Explicit commit persistence VERIFIED; automatic platform shutdown registration remains unresolved.',
 'session_boot_state':'Empty root:daemon logind.didRunThisBoot survived from Oct20. Guarded removal only before logind existed, in genuine single-user fresh boot. Native first session starts, LFSM session owner/agent registration returns0, genuine SetupAssistantSpringboard launches. Proper automatic boot-scoped cleanup remains packaging work.',
 'next_native_failure':'mbsystemadministration cannot create setup temporary RAM-disk home. hdik -drivekey system-image=yes -nomount ram://400000 returns e00002c0 NoDevice; IOHDIXController absent from cache/registry. SetupAssistantSpringboard exits255, causing prompt-session restart. No setup completion flag created.',
 'avx':'Native AVX1 and AVX2 both1 throughout. CPU source restored to enabled baseline; no AVX VMX masks used.',
 'regression':'All23 native pid_for_task capability checks pass again. Genuine HFS fsck and prior private layout preserved.',
 'limits':['No Monterey desktop/input/downloaded GUI-app acceptance','Sleep/resume unsupported','Automatic NVRAM sync and fresh run-state lifecycle not promoted','Keybag/user-login initialization incomplete'],
 'evidence':{x:{'bytes':(w/'logs'/x).stat().st_size,'sha256':hashlib.sha256((w/'logs'/x).read_bytes()).hexdigest()} for x in logs},
 'overall_goal':'ACTIVE'
}
p=Path('logs/monterey-efi-nvram-session-runtime-20261025-ae.json')
assert not (r/p).exists()
for base in (r,w):(base/p).write_text(json.dumps(report,indent=2)+'\n')
note='''

### 2026-10-25 — Genuine EFI NVRAM commits persist; fresh logind session reaches Setup Assistant

AD binds original AppleEFIRuntime2.1 to the actual ACPIPlatformExpert using codeless matching metadata, with no Apple binary changes. Exact original AppleEFINVRAM startup rejects pre-existing options; explicit loader native-efi-nvram=1 leaves that node for the genuine driver to create. The default loader mode is preserved, with reviewable three-file patch and successful build/replay. AE registers/matches/activates both genuine drivers. A native write/read initially succeeded but the first cold read failed: Apple's driver caches ordinary writes until sync. Original IONVRAM-SYNCNOW-PROPERTY request commits to actual EFI and returns0. After native sync/unmount/CPU halt and host stop/start of the same VM, read-only single-user nvram returns en-US:0 without rewriting it. Explicit-commit cold persistence VERIFIED. Automatic platform shutdown registration/sync remains to implement; do not count mere immediate readback as persistent firmware write.

Original loginwindow now passes Language Chooser with genuine normal language preferences. It initially failed registration because logind's empty didRunThisBoot marker dated Oct20 survived on HFS and forced recovery without any session processes. Guarded deletion only in fresh single-user boot, before live logind, allows genuine session creation: session owner and agent registration both return0, then original SetupAssistantSpringboard launches. Proper boot-run-state lifecycle must be packaged and tested; no live first-run spoof or AppleSetupDone flag.

Next precise failure: original mbsystemadministration cannot create its temporary setup home because hdik -drivekey system-image=yes -nomount ram://400000 returns e00002c0 NoDevice. IOHDIXController is absent. Original Monterey493 driver and seven actual backing/image plugins link successfully against the existing kernel with one source IOStorageFamily2.1 provider. The separate AppleDiskImages2 driver needs two unported thread-attribute KPIs and is not included in the legacy-hdik candidate. Fresh AF native 16MiB RAM attach must pass before genuine multiuser setup. Native runtime not accepted at this checkpoint.

AVX1/2 both1 on cold boot and all23 PID lookup capability tests repeat PASS. Four-CPU source/kernel unchanged. Native session registration is progress, not a desktop: VNC Apple progress screen, SetupAssistant retries after ram-disk failure, no Monterey input or downloaded GUI-app acceptance. Native halt/unmount verified before preserving AE as AF parent. Overall goal active. Evidence logs/monterey-efi-nvram-session-runtime-20261025-ae.json, focused EFI loader patch, exact raw serial logs and disassembly.
'''
for base in (r,w):
 p=base/'NOTES.md';s=p.read_text();assert '### 2026-10-25 — Genuine EFI NVRAM commits persist' not in s;p.write_text(s+note)
 p=base/'PLAN.md';s=p.read_text();old=next(x for x in s.splitlines() if x.startswith('## Phase 3 '));new='## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: DER/render-port/PID lookup/HFS path and fresh session registration verified; genuine EFI NVRAM explicit-commit cold persistence verified. Original Setup Assistant reaches missing hdik RAM-disk provider. AVX enabled. No Monterey desktop/input/app acceptance; sleep/resume unsupported.]';s=s.replace(old,new);p.write_text(s)
print(p)
print('Recorded verified native persistence and session advancement; unsupported automatic lifecycle paths remain explicit')
