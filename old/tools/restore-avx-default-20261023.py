from pathlib import Path
import difflib, hashlib, json, shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
root = r / 'src/ravynos/Kernel/xnu'
snapshot = r / 'build/sse2-fpu-profile-20261023-before'
patch = r / 'patches/sse2-fpu-profile-20261023.patch'
files = ['osfmk/i386/cpuid.c', 'osfmk/i386/fpu.c']
diff = ''
report = {'reason': 'Reject failed optional SSE2 experiment; restore verified AVX-capable source while preserving every earlier project change.', 'files': {}}
for rel in files:
    before, current = snapshot / rel, root / rel
    diff += ''.join(difflib.unified_diff(before.read_text().splitlines(True), current.read_text().splitlines(True), fromfile='a/Kernel/xnu/'+rel, tofile='b/Kernel/xnu/'+rel))
    report['files'][rel] = {'experimental_sha256': hashlib.sha256(current.read_bytes()).hexdigest(), 'restored_sha256': hashlib.sha256(before.read_bytes()).hexdigest()}
assert diff == patch.read_text(), 'Source drift: refusing to overwrite changes outside the preserved experimental patch'
dest = r / 'build/sse2-rejected-source-20261023'
assert not dest.exists()
for rel in files:
    saved = dest / rel
    saved.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / rel, saved)
    shutil.copy2(snapshot / rel, root / rel)
    assert (root / rel).read_bytes() == (snapshot / rel).read_bytes()
report['rejected_patch_sha256'] = hashlib.sha256(patch.read_bytes()).hexdigest()
for base in [r, w]:
    (base / 'logs/restore-avx-default-20261023.json').write_text(json.dumps(report, indent=2)+'\n')
shutil.copy2(w / 'tools/restore-avx-default-20261023.py', r / 'tools/restore-avx-default-20261023.py')
print(json.dumps(report, indent=2))
