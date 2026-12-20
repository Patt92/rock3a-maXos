from pathlib import Path
import hashlib
import json
import re
import shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
data = (w / 'logs/monterey-desktop-coteditor-20261025-aj-serial.raw').read_bytes()
s = data.replace(b'\r', b'').decode(errors='replace')
assert 'RAVYN_SETUP_ACK_2=0' in s
assert 'PROTECTED_NATIVE checks=24 failures=0 result=PASS' in s
assert 'hw.optional.avx1_0: 1' in s and 'hw.optional.avx2_0: 1' in s
assert '70037730dbb09fe542495f418388254c4c80fd09c3ad27fbf800343c9cdec924' in s
assert 'kCGSSessionUserIDKey=501 kCGSSessionUserNameKey=ravynlab kCGSSessionOnConsoleKey=1 kCGSessionLoginDoneKey=1' in s
assert 'RAVYN_CMD_END:app_payload_mount_ro code=71' in s
tail = s[s.rfind('RAVYN_CMD_BEGIN:aj_clean_kernel_handoff'):]
assert 'AJ_NVRAM_SYNC_EXIT=0' in tail and 'unmount initiated on MontereyLab' in tail and 'CPU halted' in tail
screens = ['monterey-desktop-coteditor-20261025-aj-early.bmp', 'monterey-desktop-coteditor-20261025-aj-password-login.png', 'monterey-desktop-coteditor-20261025-aj-cold-desktop.png', 'monterey-desktop-coteditor-20261025-aj-cold-chess.png']
report = {'vm': 'monterey-desktop-coteditor-20261025-aj', 'parent': 'Cleanly halted interactive AI desktop', 'cold_desktop': 'VERIFIED fresh4-core cold VM after genuine fsck0 and documented single-user preparation: persisted account authenticates through real login UI, Finder/Dock desktop returns, original Chess reopens saved two-move position and exact file hash persists.', 'probes': 'Protected protocol24/24, actual surface/task probes and AVX1/2 both1 repeat.', 'payload_failure': 'Actual64MiB SATA disk2 is present. Native mount_msdos -o ro invokes kextload/kmutil, then returns71 ENOTSUP. Source msdosfs1.10 is prelinked but its pure VFS module has no IOKit personality and was not started by legacy daemon handoff. Full kmutil collection loading remains unsupported.', 'fix_candidate': {'patch': 'patches/legacy-prelinked-filesystem-start-20261025.patch', 'kernel_sha256': 'b759d37dcddfaac8ee1940956aa20541604206d09c598694a423fd9378a2da84', 'cache_sha256': '86dc8f8e486522360edc2fb5cdead2cd8da9986dd3b0ad041910344ae7065e59', 'scope': 'Existing explicit authenticated kernelmanagerd_legacy startup now invokes actual OSKext loading for executable prelinked pure filesystem modules, excludes DriverKit/explicit-load/non-prelinked input, propagates real filesystem failure, preserves unsupported SystemKC outcome.', 'validation': 'Kernel build and70-unique-bundle prelink pass, one-file patch replay byte-identical. AK runtime next; not accepted yet.'}, 'handoff': 'Native NVRAM explicit sync0, HFS unmount and CPUhalt; only then exact host stop, AJ preserved as AK parent.', 'serial_sha256': hashlib.sha256(data).hexdigest(), 'screenshots_sha256': {p: hashlib.sha256((w/'logs'/p).read_bytes()).hexdigest() for p in screens}, 'overall_goal': 'ACTIVE; downloaded Monterey GUI app not run yet, Windows/Linux packaging and alternative DE remain.'}
for base in (r, w):
    dest = base / 'logs/monterey-cold-desktop-runtime-20261025-aj.json'
    assert not dest.exists()
    dest.write_text(json.dumps(report, indent=2) + '\n')
for p in screens:
    shutil.copy2(w/'logs'/p, r/'logs'/p)
note = '''

### 2026-10-25 — Cold Monterey desktop and Chess repeat; real filesystem startup gap isolated

AI completed native NVRAM explicit sync0, HFS unmount and CPU halted before exact host stop. VMware vmware-vmx SHA18405BD3E448AF31A70BC61ACDB1113FF714BF7E3043E31EFCE5BF559A8ED45A still matches original and its Broadcom signature is Valid. No unlocker or VMware executable patch. Native UTC epoch1792951140 matches host queue time2026-10-25T17:59:00.260Z; GUI/unified logs use local PDT, explaining the7-hour UTC display difference.

Fresh4-core AJ child completes genuine fsck0 and documented single-user marker/NVRAM/probe preparation, then reaches the ordinary persisted-account login screen. Real password entry returns Finder/Dock desktop; actual Chess reopens saved e2e4/e7e6 position, with SHA70037730dbb09fe542495f418388254c4c80fd09c3ad27fbf800343c9cdec924 unchanged. Surface/task/protected24 checks and AVX1/2 both1 repeat. This verifies a prepared cold desktop/app cycle; automatic boot-run-state handling remains packaging work.

Publisher CotEditor4.0.9 payload is copied separately and hash-verified, but not executed on Monterey yet. Actual64MiB SATA disk2 is present; read-only FAT mount invokes Monterey kmutil and fails ENOTSUP71. Source msdosfs1.10 was already prelinked but has empty IOKitPersonalities, so publishing catalogue personalities does not invoke its genuine msdosfs_module_start/vfs_fsadd. The opt-in legacy kernelmanagerd handoff now starts eligible executable prelinked pure filesystem modules through actual OSKext loader, excludes DriverKit/explicit-load/non-prelinked daemon input, and leaves readiness pending on real load failure. Existing SystemKC/DriverKit unsupported outcomes remain. One-file patch replay is byte-identical; kernel build and70-bundle prelink pass. New AK runtime is next, not accepted yet. Kernel b759d37dcddfaac8ee1940956aa20541604206d09c598694a423fd9378a2da84; full cache86dc8f8e486522360edc2fb5cdead2cd8da9986dd3b0ad041910344ae7065e59.

AJ also completed native NVRAM sync0/unmount/CPUhalt before host stop and is preserved as AK parent. Evidence logs/monterey-cold-desktop-runtime-20261025-aj.json, patches/legacy-prelinked-filesystem-start-20261025.patch and source/build/prelink/replay reports. Overall goal active; downloaded Monterey GUI app, normal WindowServer path, automatic boot/NVRAM lifecycle, delivery and final alternative DE remain.
'''
for base in (r, w):
    p = base/'NOTES.md'; old = p.read_text(); assert '### 2026-10-25 — Cold Monterey desktop and Chess repeat' not in old; p.write_text(old+note)
    p = base/'PLAN.md'; old = p.read_text(); old_heading = next(x for x in old.splitlines() if x.startswith('## Phase 3 ')); heading = '## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey four-core Finder/Dock desktop, real password login, Terminal/kernel/AVX, System Information and Chess3D save/quit/reopen VERIFIED, repeated in prepared cold AJ boot. Downloaded Monterey app pending FAT module startup fix under AK test. WindowServer process -x, HFS without APFS SecureToken/FileVault and unsupported sleep/resume remain. AVX1/2 enabled.]'; p.write_text(old.replace(old_heading,heading))
shutil.copy2(w/'tools/record-cold-desktop-20261025-aj.py',r/'tools/record-cold-desktop-20261025-aj.py')
print('Recorded prepared cold desktop/app repeat, actual FAT failure and compiled/replayed real-loader fix candidate.')
