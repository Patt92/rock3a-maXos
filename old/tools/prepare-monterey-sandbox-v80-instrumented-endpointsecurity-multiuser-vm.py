#!/usr/bin/env python3
"""Prepare an isolated Monterey v80 test VM with a fresh root COW overlay."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import uuid

ROOT=Path("/mnt/build/ravynOS")
WINDOWS_VMWARE=Path("/mnt/c/Users/Whoever/Documents/ravynOS/vmware")
VM_PARENT=WINDOWS_VMWARE/"monterey-actual-root-cachepath"
VM_NAME="monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k"
VM_DIR=WINDOWS_VMWARE/VM_NAME
OVERLAY_NAME="monterey-root-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k.vmdk"
OVERLAY=VM_PARENT/OVERLAY_NAME
BASE=VM_PARENT/"monterey-root-cachepath.vmdk"
NVRAM_SOURCE=VM_PARENT/"monterey-root-cachepath.nvram"
SERVICES_SOURCE=ROOT/"images/services-monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k.vmdk"
SERVICES_MANIFEST=ROOT/"logs/services-monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k.json"
UTILS_SOURCE=ROOT/"images/monterey-iokit-userclient-filter-observer-recovered-utils.vmdk"
TEMPLATE=ROOT/"logs/monterey-iokit-userclient-filter-observer-after.vmx"
REPORT=ROOT/"logs/monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-vm.json"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

assert VM_DIR.exists() == OVERLAY.exists(), "Partial VM preparation requires manual review"
already_prepared = VM_DIR.exists()
for path in (BASE,NVRAM_SOURCE,SERVICES_SOURCE,UTILS_SOURCE,TEMPLATE,SERVICES_MANIFEST):
    assert path.is_file(), f"Missing input {path}"
manifest=json.loads(SERVICES_MANIFEST.read_text())
assert manifest["inputs"]["images/kernelcache-monterey-sandbox-v80-instrumented-endpointsecurity-20261022-k-fat"] == "cd7234a66d87dd2c1fab3ec673b535f9bb934c6cb8aa2fa1c058e2e27353c02e"
info=json.loads(subprocess.check_output(["qemu-img","info","--output=json",str(BASE)],text=True))
assert info["format"]=="vmdk" and info["virtual-size"]==137438953472
services=VM_DIR/"services-monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k.vmdk"
utils=VM_DIR/"monterey-sandbox-v80-utils.vmdk"
nvram=VM_DIR/(VM_NAME+".nvram")
vmx=VM_DIR/(VM_NAME+".vmx")
if not already_prepared:
    subprocess.run(["qemu-img","create","-f","vmdk","-F","vmdk","-b",BASE.name,OVERLAY_NAME],
                   cwd=VM_PARENT,check=True,stdout=subprocess.PIPE,text=True)
    VM_DIR.mkdir()
    shutil.copy2(SERVICES_SOURCE,services)
    shutil.copy2(UTILS_SOURCE,utils)
    shutil.copy2(NVRAM_SOURCE,nvram)
    s=TEMPLATE.read_text()
    def set_value(key,value):
        global s
        pattern=r"(?m)^"+re.escape(key)+r" = .*?$"
        s,count=re.subn(pattern,lambda _m:key+' = "'+value+'"',s)
        assert count==1,(key,count)
    set_value("displayName","ravynOS Monterey Sandbox v80 EndpointSecurity multiuser test")
    set_value("serial0.fileName",r"\\.\pipe\ravynos-"+VM_NAME)
    set_value("RemoteDisplay.vnc.port","5942")
    set_value("sata0:0.fileName",services.name)
    set_value("sata0:1.fileName",r"..\monterey-actual-root-cachepath" + "\\" + OVERLAY_NAME)
    set_value("sata0:2.fileName",utils.name)
    set_value("nvram",nvram.name)
    set_value("extendedConfigFile",VM_NAME+".vmxf")
    set_value("vmxstats.filename",VM_NAME+".scoreboard")
    vm_uuid=uuid.uuid4().bytes
    raw=bytes([0x56,0x4d])+vm_uuid[2:]
    fmt=" ".join(f"{x:02x}" for x in raw[:8])+"-"+" ".join(f"{x:02x}" for x in raw[8:])
    set_value("uuid.bios",fmt)
    set_value("uuid.location",fmt)
    vmx.write_text(s)
else:
    assert all(p.is_file() for p in (services,utils,nvram,vmx))
    assert sha(services)==sha(SERVICES_SOURCE)
    assert sha(utils)==sha(UTILS_SOURCE)
    assert sha(nvram)==sha(NVRAM_SOURCE)
overlay_info=json.loads(subprocess.check_output(["qemu-img","info","--output=json",str(OVERLAY)],text=True))
assert overlay_info.get("backing-filename")==BASE.name
assert f'sata0:0.fileName = "{services.name}"' in vmx.read_text()
assert f'sata0:1.fileName = "..\\monterey-actual-root-cachepath\\{OVERLAY_NAME}"' in vmx.read_text()
files=[vmx,OVERLAY,services,utils,nvram]
report={
 "status":"PREPARED; native runtime untested",
 "reused_existing_preparation":already_prepared,
 "vmx":str(vmx),
 "root_overlay":str(OVERLAY),
 "root_overlay_info":overlay_info,
 "root_base":str(BASE),
 "root_base_bytes":BASE.stat().st_size,
 "root_base_mtime_ns":BASE.stat().st_mtime_ns,
 "root_base_info":info,
 "efi_source":str(SERVICES_SOURCE),
 "efi_source_sha256":sha(SERVICES_SOURCE),
 "utility_source_sha256":sha(UTILS_SOURCE),
 "serial_pipe":r"\\.\pipe\ravynos-"+VM_NAME,
 "vnc_port":5942,
 "vmx_settings":{"guestOS":"other-64","firmware":"efi","numvcpus":4,"memsize_mb":8192},
 "files":{str(p):{"bytes":p.stat().st_size,"sha256":sha(p)} for p in files}
}
REPORT.write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report,indent=2))
