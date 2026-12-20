from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil
import subprocess

parser = argparse.ArgumentParser(description="Build a new ARM Recovery input set from a built kernel and preserved HFS media.")
parser.add_argument("base")
parser.add_argument("name")
parser.add_argument("--boot-extra",default="")
args=parser.parse_args()
for name in [args.base,args.name]:
    if not re.fullmatch(r"arm-recovery-[A-Za-z0-9-]+",name):
        parser.error("expected an arm-recovery profile name")
arm=Path(__file__).resolve().parents[1]
base=arm/"images"/args.base
profile=arm/"images"/args.name
kernel=arm/"build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837"
old=json.loads((base/"inputs.json").read_text())
uuid=old["platform_uuid"]
extra="ravyn_rootless_compat=1 ravyn_taskgated_bootstrap=1 ravyn_recovery_hfs=1 bs_data_size=512"
if args.boot_extra:
    extra+=" "+args.boot_extra
cmd=["python3",str(arm/"tools/prepare-pi3-kernel.py"),"--name",args.name,"--board","pi5-core",
     "--reference-cpu","neoverse-v1","--arm64e-reference","--framebuffer","--serial-mode","3",
     "--kernel",str(kernel),"--ramdisk",str(base/"ramdisk.img"),"--recovery-data",
     str(base/"ramdisk-Data.img"),"--recovery-volumes",str(base/"ramdisk-Volumes.img"),
     "--platform-uuid",uuid,"--link-ramdisks","--extra-boot-args",extra]
with (arm/"logs"/(args.name+"-prepare.json")).open("x") as log:
    subprocess.run(cmd,stdout=log,check=True)
symbols=profile/"kernel.arm64.unstripped"
shutil.copyfile(str(kernel)+".unstripped",symbols)
manifest=profile/"inputs.json"
m=json.loads(manifest.read_text())
for image in ["ramdisk.img","ramdisk-Data.img","ramdisk-Volumes.img"]:
    if m["files"][image] != old["files"][image]:
        raise RuntimeError("Recovery media hash changed: "+image)
m["files"][symbols.name]=hashlib.sha256(symbols.read_bytes()).hexdigest()
m["parent_profile"]=str(base)
manifest.write_text(json.dumps(m,indent=2)+"\n")
print("Prepared",args.name,"kernel",m["kernel_sha256"],"platform UUID",uuid,flush=True)

