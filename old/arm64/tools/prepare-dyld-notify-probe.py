#!/usr/bin/env python3
"""Clone the preserved b470 profile and add only a standalone dyld IPC probe."""
from pathlib import Path
import argparse, hashlib, json, re, shutil, subprocess
r=Path(__file__).resolve().parents[2]
a=r/"arm64"
p=argparse.ArgumentParser()
p.add_argument("--name",default="arm-dyld-notify-audit-01")
p.add_argument("--probe-build",default="dyld-notify-probe-01")
args=p.parse_args()
assert re.fullmatch(r"[A-Za-z0-9_-]+",args.name)
assert re.fullmatch(r"[A-Za-z0-9_-]+",args.probe_build)
base=a/"images/arm-launchd-permissions-03"
out=a/"images"/args.name
probe=a/"build"/args.probe_build/"probe"
expected="b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9"
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(base/"kernel.arm64.macho")==expected
before=sha(base/"ramdisk.img")
assert not out.exists()
shutil.copytree(base,out)
tool=a/"build/libdmg-hfsplus/hfs/hfsplus"
for operation in [("add",str(probe),"/bin/ravyn-dyld-notify-probe"),
             ("chmod","755","/bin/ravyn-dyld-notify-probe"),
             ("extract","/bin/ravyn-dyld-notify-probe",
              str(a/"build"/args.probe_build/"probe.readback"))]:
    subprocess.run([str(tool),str(out/"ramdisk.img"),*operation],
                   check=True,capture_output=True,text=True)
assert (a/"build"/args.probe_build/"probe.readback").read_bytes()==probe.read_bytes()
assert sha(base/"ramdisk.img")==before
m=json.loads((out/"inputs.json").read_text())
m["status"]="isolated standalone dyld IPC probe root prepared; runtime pending"
m["files"]["ramdisk.img"]=sha(out/"ramdisk.img")
m["probe"]={"path":"/bin/ravyn-dyld-notify-probe","binary_sha256":sha(probe),
            "source_sha256":sha(a/"tools/dyld-notify-probe.c")}
m["base_profile"]=str(base)
m["base_ramdisk_sha256_before"]=before
m["base_ramdisk_sha256_after"]=sha(base/"ramdisk.img")
(out/"inputs.json").write_text(json.dumps(m,indent=2)+"\n")
(a/"logs"/(args.name+"-prepare.json")).write_text(json.dumps(m,indent=2)+"\n")
print(json.dumps({"profile":str(out),"kernel_sha256":expected,
                  "root_sha256":m["files"]["ramdisk.img"],
                  "base_ramdisk_unchanged":True,"probe":m["probe"]},indent=2))
