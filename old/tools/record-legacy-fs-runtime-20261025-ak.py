from pathlib import Path
import hashlib
import json
import shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p = w / 'logs/monterey-legacy-fs-20261025-ak-serial.raw'
raw = p.read_bytes()
s = raw.replace(b'\r', b'').decode(errors='replace')
for expected in [
    'PROTECTED_NATIVE checks=24 failures=0 result=PASS',
    'hw.optional.avx1_0: 1', 'hw.optional.avx2_0: 1',
    'filesystem start bundle=com.apple.filesystems.msdosfs result=0',
    'RAVYN_CMD_END:payload_mount_ro_ak code=0',
    '969e891f4a36146c317150806fee01559d177f956734595c73537affc8897e79',
    'RAVYN_CMD_END:coteditor_attach_ak code=0',
    'RAVYN_CMD_END:coteditor_source_signature_ak code=0',
    'RAVYN_CMD_END:coteditor_install_ak code=0',
    'verify_code_directory returned 0xfffffed0',
    'name=CotEditor signal=9',
    'RAVYN_CMD_END:coteditor_unmount_ak code=0',
]:
    assert expected in s, expected
report = {
    'profile': 'monterey-legacy-fs-20261025-ak',
    'kernel_sha256': 'b759d37dcddfaac8ee1940956aa20541604206d09c598694a423fd9378a2da84',
    'cache_sha256': '86dc8f8e486522360edc2fb5cdead2cd8da9986dd3b0ad041910344ae7065e59',
    'filesystem_start': 'VERIFIED actual source msdosfs module starts through opt-in OSKext legacy handoff; read-only FAT disk2 mount succeeds and publisher DMG SHA256 matches.',
    'disk_image': 'VERIFIED unchanged Monterey hdiutil verifies every checksum and mounts original CotEditor4.0.9 HFS DMG; strict native signature validation passes before and after ditto installation.',
    'downloaded_app': 'NOT ACCEPTED: open returns0 but actual CotEditor is killed9 by AMFI. Catalina AMFI driver RPC1000 sends a complex message with a port descriptor; original Monterey amfid RPC1000 handler rejects complex input with MIG_BAD_ARGUMENTS -304. Matching Monterey AMFI/CoreTrust kernel dependency and MAC ABI audit in progress.',
    'regressions': 'Native surface/task/protected24 checks pass; real login reaches desktop; AVX1/2 both1. New mds SIGABRT observed after volume attachment, Spotlight not accepted. Existing sysextd/locationd failures remain.',
    'media_cleanup': 'Native hdiutil detach and FAT umount complete0.',
    'serial_snapshot_sha256': hashlib.sha256(raw).hexdigest(),
    'serial_snapshot_bytes': len(raw),
    'lifecycle': 'Live VM at report checkpoint; do not infer clean halt.',
    'overall_goal': 'ACTIVE',
}
note = '''

### 2026-10-25 — FAT startup fix passes native I/O; downloaded-app AMFI protocol mismatch proven

AK starts genuine source msdosfs through the opt-in authenticated legacy OSKext handoff. Real read-only disk2 FAT mount now returns0; original publisher CotEditor4.0.9 DMG hashes to969e891f4a36146c317150806fee01559d177f956734595c73537affc8897e79. Original Monterey hdiutil verifies the DMG checksums and mounts its HFS volume. Native codesign --verify --deep --strict returns0 on source and unchanged installed bundle. Native detach/umount both0. Filesystem fix now has actual mount/read/hash acceptance, beyond build/module-start evidence.

Normal UID501 open returns0, but actual CotEditor is killed9 before executing: AMFI verify_code_directory returns0xfffffed0 (-304 MIG_BAD_ARGUMENTS). Exact original Catalina AMFI stub uses complex request RPC1000 with a port descriptor; Monterey amfid RPC1000 handler at10000adb8 requires a noncomplex request and rejects complex input immediately. This is a genuine inter-version protocol mismatch, not AVX. Original publisher app remains unchanged, no signing-policy bypass or re-signing. Matching Monterey AMFI/CoreTrust API and modern MAC hook audit is underway. Extracted original donor binaries and disassembly retained with provenance/hash reports.

Real four-core password desktop and native surface/task/protected24 checks repeat. AVX1/2 remain1. One mds SIGABRT after mounting the new image is an additional unaccepted service result; recurring sysextd/locationd faults remain. No Metal/acceleration claim; WindowServer process -x, HFS SecureToken/FileVault, manual sleep/resume, automatic boot-state/NVRAM handling and delivery remain open. Overall goal ACTIVE. Evidence logs/monterey-legacy-fs-runtime-20261025-ak.json.
'''
for base in (r, w):
    dest = base / 'logs/monterey-legacy-fs-runtime-20261025-ak.json'
    assert not dest.exists()
    dest.write_text(json.dumps(report, indent=2) + '\n')
    p = base / 'NOTES.md'
    old = p.read_text()
    assert '### 2026-10-25 — FAT startup fix passes native I/O' not in old
    p.write_text(old + note)
    p = base / 'PLAN.md'
    old = p.read_text()
    heading = next(line for line in old.splitlines() if line.startswith('## Phase 3 '))
    p.write_text(old.replace(heading, '## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey four-core password desktop, Finder/Terminal/System Information and Chess3D save/quit/reopen verified across prepared cold boots. FAT module and real DMG mounting now pass. Downloaded CotEditor installs and verifies, but launch is killed by Catalina AMFI to Monterey amfid RPC1000 protocol mismatch; matching driver backport under investigation. AVX1/2 enabled. WindowServer process -x and automatic boot lifecycle remain open.]'))
shutil.copy2(w/'tools/record-legacy-fs-runtime-20261025-ak.py', r/'tools/record-legacy-fs-runtime-20261025-ak.py')
print('Recorded native filesystem fix, strict signature/install success, and actual AMFI launch failure.')
