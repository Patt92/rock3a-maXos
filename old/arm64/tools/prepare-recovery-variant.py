from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import struct
import uuid

parser = argparse.ArgumentParser(description="Derive a Recovery HFS boot profile without modifying its parent.")
parser.add_argument("base")
parser.add_argument("name")
parser.add_argument("--hook",type=Path)
parser.add_argument("--boot-extra")
parser.add_argument("--platform-uuid",type=uuid.UUID)
args = parser.parse_args()
for name in [args.base,args.name]:
    if not name.startswith("arm-recovery-") or not name.replace("-","").isalnum():
        parser.error("expected an arm-recovery profile name")
arm = Path(__file__).resolve().parents[1]
before = arm/"images"/args.base
after = arm/"images"/args.name
build = arm/"build"/args.name
build.mkdir()
after.mkdir()
inputs = json.loads((before/"inputs.json").read_text())
inputs["parent_profile"] = str(before)
changed = set()
if args.hook:
    changed.add("ramdisk.img")
if args.boot_extra or args.platform_uuid:
    changed.add("boot-args.bin")
if args.platform_uuid:
    changed.add("device-tree.bin")
for name in inputs["files"]:
    if name not in changed:
        os.link(before/name, after/name)
if args.hook:
    hook_path = "/System/Volumes/Data/private/etc/rc.diag.cdrom"
    hook = build/"rc.diag.cdrom"
    hook.write_bytes(args.hook.read_bytes())
    subprocess.run(["/bin/bash","-n",str(hook)],check=True)
    subprocess.run(["cp","--reflink=auto","--sparse=always",str(before/"ramdisk.img"),str(after/"ramdisk.img")],check=True)
    hfs = arm/"build/libdmg-hfsplus/hfs/hfsplus"
    patch = build/"patch.tsv"
    patch.write_text(f"f\t100755\t0\t0\t0\t3660681600\t{hook_path}\t{hook.name}\t\n")
    subprocess.run([str(hfs),str(after/"ramdisk.img"),"rm",hook_path],stdout=subprocess.DEVNULL,check=True)
    subprocess.run([str(arm/"build/recovery-hfs-data-02/import-hfs"),str(after/"ramdisk.img"),str(build),str(patch)],check=True)
    assert subprocess.check_output([str(hfs),str(after/"ramdisk.img"),"cat",hook_path]) == hook.read_bytes()
if args.boot_extra or args.platform_uuid:
    boot = bytearray((before/"boot-args.bin").read_bytes())
    if args.boot_extra:
        extra = args.boot_extra.encode("ascii")
        if b"\0" in extra or b"\n" in extra:
            parser.error("invalid boot argument")
        cmdline = boot[108:716].split(b"\0",1)[0] + b" " + extra
        if len(cmdline) >= 608:
            parser.error("boot arguments too long")
        boot[108:716] = cmdline.ljust(608,b"\0")
    if args.platform_uuid:
        tree = bytearray((before/"device-tree.bin").read_bytes())
        assert struct.unpack_from("<I",boot,104)[0] == len(tree)
        assert b"options\0" not in tree and b"platform-uuid\0" not in tree
        children = struct.unpack_from("<I",tree,4)[0]
        struct.pack_into("<I",tree,4,children+1)
        tree.extend(struct.pack("<II",2,0))
        for name,payload in [(b"name",b"options\0"),(b"platform-uuid",args.platform_uuid.bytes)]:
            tree.extend(struct.pack("<32sI",name,len(payload)))
            tree.extend(payload)
            tree.extend(bytes((-len(payload))%4))
        assert len(tree)<=0x4000
        struct.pack_into("<I",boot,104,len(tree))
        (after/"device-tree.bin").write_bytes(tree)
        inputs["platform_uuid"] = str(args.platform_uuid)
    (after/"boot-args.bin").write_bytes(boot)
for name in changed:
    with (after/name).open("rb") as f:
        inputs["files"][name] = hashlib.file_digest(f,"sha256").hexdigest()
(after/"inputs.json").write_text(json.dumps(inputs,indent=2)+"\n")
print("Prepared",after,flush=True)

