from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess

root = Path("/mnt/build/ravynOS/arm64")
before = root / "images/arm-recovery-hfs-data-02"
after = root / "images/arm-recovery-hfs-data-03"
old_build = root / "build/recovery-hfs-data-02"
build = root / "build/recovery-hfs-data-03"
build.mkdir()
after.mkdir()
inputs = json.loads((before / "inputs.json").read_text())
for name in inputs["files"]:
    if name not in {"ramdisk.img", "ramdisk-Data.img"}:
        os.link(before / name, after / name)
for name in ["ramdisk.img", "ramdisk-Data.img"]:
    subprocess.run(["cp", "--reflink=auto", "--sparse=always", str(before / name), str(after / name)], check=True)

data_prefix = "/System/Volumes/Data"
rows = []
for line in (root / "build/recovery-base-full-01/import.tsv").read_text().splitlines():
    row = line.split("\t")
    if row[6].startswith(data_prefix + "/"):
        row[6] = row[6][len(data_prefix):]
        rows.append("\t".join(row))
data_manifest = build / "Data.tsv"
data_manifest.write_text("\n".join(rows) + "\n")
with (build / "Data-import.log").open("w") as log:
    subprocess.run([str(old_build / "import-hfs"), str(after / "ramdisk-Data.img"), str(root / "build/recovery-base-full-01/files"), str(data_manifest)], stdout=log, stderr=subprocess.STDOUT, check=True)

hook = old_build / "rc.diag.cdrom"
new_hook = build / hook.name
line = "/usr/bin/ditto /System/Library/Templates/Data /System/Volumes/Data/"
original = hook.read_text()
assert original.count(line) == 1
new_hook.write_text(original.replace(line, '# Data was populated offline with the original file flags and ownership.\n/bin/test -f /System/Volumes/Data/private/etc/passwd'))
patch = (old_build / "patch.tsv").read_text()
hook_path = data_prefix + "/private/etc/" + hook.name
replacement = [line for line in patch.splitlines() if "\t" + hook_path + "\t" in line]
assert len(replacement) == 1
patch_file = build / "patch.tsv"
patch_file.write_text(replacement[0] + "\n")
hfs = root / "build/libdmg-hfsplus/hfs/hfsplus"
subprocess.run([str(hfs), str(after / "ramdisk.img"), "rm", hook_path], stdout=subprocess.DEVNULL, check=True)
subprocess.run([str(old_build / "import-hfs"), str(after / "ramdisk.img"), str(build), str(patch_file)], check=True)
with (build / "hook-readback").open("wb") as f:
    subprocess.run([str(hfs), str(after / "ramdisk.img"), "cat", hook_path], stdout=f, check=True)
assert (build / "hook-readback").read_bytes() == new_hook.read_bytes()
for name in ["ramdisk.img", "ramdisk-Data.img"]:
    with (after / name).open("rb") as f:
        inputs["files"][name] = hashlib.file_digest(f, "sha256").hexdigest()
inputs["recovery_data_preseed"] = {"record_count": len(rows), "manifest": str(data_manifest)}
(after / "inputs.json").write_text(json.dumps(inputs, indent=2) + "\n")
print(json.dumps({"profile": str(after), "data_records": len(rows), "inputs": inputs}, indent=2))

