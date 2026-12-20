"""Record native protected-exception and deterministic metaclass regressions."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
old = w / 'logs/monterey-protected-meta-20261025-ai-serial.raw'
restart = w / 'logs/monterey-protected-meta-20261025-ai-resume-serial.raw'
texts = [p.read_bytes().replace(b'\r', b'').decode(errors='replace') for p in (old, restart)]
for text in texts:
    assert 'PROTECTED_NATIVE checks=24 failures=0 result=PASS' in text
    assert 'PROTECTED_WIRE id=2408 size=80 descriptors=1 exception=1 count=2' in text
    assert 'hw.optional.avx1_0: 1' in text and 'hw.optional.avx2_0: 1' in text
assert 'RAVYN_SETUP_ACK_2=0' in texts[1]
assert '** The volume MontereyLab appears to be OK.' in texts[1]
names = ['kernel-monterey-protected-exception-base-20261025',
         'kernel-monterey-protected-exception-meta-base-20261025']
vtable = []
for name in names:
    nm = subprocess.check_output(['llvm-nm', str(r / 'build' / name)], text=True)
    vtable.append(next(line for line in nm.splitlines() if line.endswith(' __ZTV8OSSymbol')))
assert vtable[0] == vtable[1] == 'ffffff8001072940 S __ZTV8OSSymbol'

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

artifacts = [
    'build/kernel-monterey-protected-exception-meta-base-20261025',
    'images/kernelcache-monterey-protected-exception-meta-20261025-fat',
    'build/native-efi-nvram-BOOTX64-20261025.EFI',
    'patches/monterey-exception-identity-protected-20261025.patch',
    'patches/metaclass-name-state-20261025.patch',
    'tools/exception-protected-native-probe-v2.c',
    'build/exception-protected-native-probe-v2-20261025',
]
screens = ['monterey-protected-meta-20261025-ai-country-prefix.png',
           'monterey-protected-meta-20261025-ai-country-continue.png',
           'monterey-protected-meta-20261025-ai-resume-setup.bmp',
           'monterey-protected-meta-20261025-ai-resume-country-scroll.png',
           'monterey-protected-meta-20261025-ai-resume-language.png']
report = {
    'vm': 'monterey-protected-meta-20261025-ai',
    'platform': 'Stock Workstation 26.0 other-64 EFI; 4 vCPU, 4 GiB, SVGA3D off. AVX1/AVX2 enabled.',
    'protected_exception': {
        'status': 'VERIFIED native child-only probe: 24 checks, zero failures, repeated after host restart.',
        'protocol': 'RPC2408, 80 bytes, one genuine task identity token descriptor, uint64 thread ID and 64-bit exception codes. Actual child fault address0x42, NAME redemption identifies child, NAME cannot read memory, failure reply permits normal SIGSEGV fallback, stale live identity rejected56.',
        'real_service': 'Original Monterey Setup Assistant now spawns and renders; prior xpcproxy EINVAL protocol gate cleared.',
        'limits': 'Corpse token creation and INSPECT redemption remain explicitly unsupported. This is not complete crash-reporting compatibility.',
        'rejected_probe_v1': 'First test wrongly reused a parent Mach port name in the forked child and failed before its intended fault. Corrected v2 has parent explicitly install the child handler and synchronize by pipe. Original failed evidence retained.',
    },
    'metaclass': {
        'status': 'VERIFIED cold boot passes SATA/root and genuine userspace with registration-state accessor.',
        'both_vtable_symbols': vtable,
        'object_vptr': 'ffffff8001072950; low byte0x50 is still ASCII P in failing AH and working AI kernels. No address workaround.',
        'fix': 'Use reserved->kext registration state under sAllClassesLock; return an owned class-name symbol, retain/copy and release correctly. Nonvirtual method, no class data/vtable layout change.',
    },
    'interaction': 'Original Setup Assistant country list accepts typed selection and actual VNC mouse Continue. Written and Spoken Languages screen reached before and after host restart. Down-arrow behavior was not verified; first attempted arrow sequence had no visible effect.',
    'restart': 'Windows LastBootUpTime 2026-10-25 04:34:25 local explains lost VM/collector. Saved VMware log ends without clean shutdown. Same exact VM restarted, genuine fsck0 required before writable mount, native surface/task/protected probes repeat. No claim of a clean pre-restart guest halt.',
    'artifact_sha256': {p: digest(r / p) for p in artifacts},
    'serial': {p.name: {'sha256': digest(p), 'bytes': p.stat().st_size} for p in (old, restart)},
    'screenshots_sha256': {p: digest(w / 'logs' / p) for p in screens},
    'remaining': ['Complete real Setup Assistant and verify Finder/Dock desktop, text entry and downloaded GUI app.', 'Normal WindowServer without process -x; accelerated graphics and sleep/resume unverified.', 'Automatic boot-run-state cleanup and NVRAM shutdown synchronization.', 'Repeated cold/native reboot and Windows/Linux packaging.', 'Alternative DE coexistence last.'],
    'overall_goal': 'ACTIVE; interactive Setup Assistant is a milestone, not full desktop or downloaded-app acceptance.',
}
rel = Path('logs/monterey-protected-meta-runtime-20261025-ai.json')
for base in (r, w):
    assert not (base / rel).exists()
    (base / rel).write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(r / 'logs/protected-meta-patch-replay-20261025.json', w / 'logs/protected-meta-patch-replay-20261025.json')
note = '''

### 2026-10-25 — Protected exception protocol verified; interactive Monterey Setup Assistant

AI passes all24 native protected-exception checks, repeated after a host restart. Genuine RPC2408 arrives as an80-byte message with one real task identity token, uint64 child thread ID, and actual fault0x42. Token redeems NAME for that child, cannot read memory, normal SIGSEGV fallback works, and the exited live identity rejects redemption56. V1 was a test-harness error: Mach port names are process-local and its child reused the parent's numeric name. V2 explicitly installs the endpoint from the parent with a pipe barrier. No PID1 debugger. Corpse tokens and INSPECT remain unsupported.

Deterministic metaclass accessor clears the AH early-boot failure. Crucial causal regression: failing AH and working AI both have OSSymbol vtable ffffff8001072940, so real object vptr ends0x50 in both. AI boots SATA/root and Apple userspace without changing that address. Actual registration state replaces the incorrect first-byte text heuristic, with owned-symbol lifetime and no class/vtable layout change. Six-file protected patch and three-file metaclass patch replay byte-identically.

Original Monterey Setup Assistant now displays the country selector, responds to typed country selection and mouse Continue, and reaches Written and Spoken Languages. AVX1/2 both1, kernel safeboot0, four CPUs; WindowServer retains its process -daemon -x diagnostic option. This is verified interactive setup UI, not yet a Finder/Dock desktop or downloaded GUI app. Down-arrow input was not accepted as verified because its first sequence had no visible effect.

Windows restarted at04:34:25 after the last capture. AI's saved VMware log ends without a guest clean-shutdown record; no guest fault is inferred from host interruption. The exact same VM restarted with mandatory genuine fsck0 before writable mount, and repeats native surface/task/protected tests plus the visible setup screen and language-page mouse interaction. Existing captures/raw logs retained. Evidence logs/monterey-protected-meta-runtime-20261025-ai.json. Goal remains active; continue genuine setup/account creation, desktop/app tests, automatic boot-state/NVRAM cleanup and reproducible packaging. Alternative DE remains last.
'''
for base in (r, w):
    notes = base / 'NOTES.md'
    text = notes.read_text()
    assert '### 2026-10-25 — Protected exception protocol verified' not in text
    notes.write_text(text + note)
    plan = base / 'PLAN.md'
    text = plan.read_text()
    old_heading = next(line for line in text.splitlines() if line.startswith('## Phase 3 '))
    heading = '## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: native protected-exception protocol24/24 and deterministic metaclass boot fix verified; real Setup Assistant renders and accepts country typing/mouse Continue, repeated after host restart. AVX1/2 enabled. Finder/Dock desktop and downloaded-app acceptance remain; WindowServer process -x and unsupported sleep/resume are limitations.]'
    plan.write_text(text.replace(old_heading, heading))
print('Recorded two native24/24 passes, same-address metaclass regression and real Setup Assistant input; full goal remains active.')
