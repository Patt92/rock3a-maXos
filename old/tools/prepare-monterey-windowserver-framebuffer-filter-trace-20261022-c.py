#!/usr/bin/env python3
"""Prepare an isolated COW Monterey framebuffer trace VM."""
from pathlib import Path
import hashlib, json, plistlib, re, shutil, subprocess, uuid

ROOT = Path("/mnt/build/ravynOS")
WIN = Path("/mnt/c/Users/Whoever/Documents/ravynOS")
VMWARE = WIN / "vmware"
PARENT_DIR = VMWARE / "monterey-actual-root-cachepath"
SOURCE_VM = VMWARE / "monterey-windowserver-sample-20261022-w"
VM_NAME = "monterey-windowserver-framebuffer-filter-trace-20261022-c"
VM_DIR = VMWARE / VM_NAME
VMX_SOURCE = SOURCE_VM / "monterey-windowserver-sample-20261022-w.vmx"
NVRAM_SOURCE = SOURCE_VM / "monterey-windowserver-sample-20261022-w.nvram"
ROOT_PARENT = PARENT_DIR / "monterey-root-monterey-windowserver-sample-20261022-w.vmdk"
ROOT_OVERLAY = PARENT_DIR / f"monterey-root-{VM_NAME}.vmdk"
SERVICES_NAME = f"services-{VM_NAME}"
SERVICES_SOURCE = ROOT / "images" / f"{SERVICES_NAME}.vmdk"
PLIST_SOURCE = ROOT / "build/monterey-kernelmanagerd-legacy-adapter-20261022-a.plist"
PLIST = ROOT / "build" / f"{VM_NAME}.plist"
CACHE = ROOT / "images/kernelcache-monterey-windowserver-framebuffer-filter-trace-20261022-fat"
KERNEL = ROOT / "build/kernel-monterey-windowserver-framebuffer-filter-trace-20261022"
LOADER = ROOT / "build/monterey-root-paniclog-BOOTX64.EFI"
VMX = VM_DIR / f"{VM_NAME}.vmx"
NVRAM = VM_DIR / f"{VM_NAME}.nvram"
REPORT = ROOT / "logs" / f"{VM_NAME}-vm.json"
WIN_REPORT = WIN / "logs" / REPORT.name
VNC_PORT = 5996

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(*args, cwd=None):
    return subprocess.run(list(map(str, args)), cwd=cwd, check=True,
                          capture_output=True, text=True)

for path in (VMX_SOURCE, NVRAM_SOURCE, ROOT_PARENT, PLIST_SOURCE, CACHE, KERNEL, LOADER):
    assert path.is_file(), f"missing input: {path}"
for path in (VM_DIR, ROOT_OVERLAY, PLIST, SERVICES_SOURCE, REPORT, WIN_REPORT):
    assert not path.exists(), f"refusing to overwrite: {path}"
source_vmx = VMX_SOURCE.read_text()
assert 'guestOS = "other-64"' in source_vmx and 'firmware = "efi"' in source_vmx
assert 'mks.enable3d = "FALSE"' in source_vmx
assert 'numvcpus = "4"' in source_vmx and 'memsize = "4096"' in source_vmx
parent_before = (ROOT_PARENT.stat().st_size, ROOT_PARENT.stat().st_mtime_ns)
parent_info = json.loads(run("qemu-img", "info", "--output=json", ROOT_PARENT).stdout)
assert parent_info["format"] == "vmdk" and parent_info["virtual-size"] == 137438953472
parent_check = run("qemu-img", "check", ROOT_PARENT)

boot_plist = plistlib.loads(PLIST_SOURCE.read_bytes())
boot_args = boot_plist["boot-args"].split()
assert "kernelmanagerd=1" in boot_args and "kernelmanagerd_legacy=1" in boot_args
assert "ravyn_fbtrace=1" not in boot_args
boot_args.append("ravyn_fbtrace=1")
boot_plist["boot-args"] = " ".join(boot_args)
PLIST.write_bytes(plistlib.dumps(boot_plist, fmt=plistlib.FMT_XML))

run("python3", ROOT / "tools/build-efi-image.py",
    "--loader", LOADER, "--cache", CACHE,
    "--plist", PLIST, "--name", SERVICES_NAME)
services_manifest = json.loads((ROOT / "logs" / (SERVICES_NAME + ".json")).read_text())
assert Path(services_manifest["image"]) == SERVICES_SOURCE
assert services_manifest["inputs"][str(CACHE)] == sha(CACHE)
assert services_manifest["inputs"][str(PLIST)] == sha(PLIST)

run("qemu-img", "create", "-f", "vmdk", "-F", "vmdk",
    "-b", ROOT_PARENT.name, ROOT_OVERLAY.name, cwd=PARENT_DIR)
VM_DIR.mkdir()
shutil.copy2(SERVICES_SOURCE, VM_DIR / SERVICES_SOURCE.name)
shutil.copy2(NVRAM_SOURCE, NVRAM)

vmx_text = source_vmx
def set_value(key, value):
    global vmx_text
    vmx_text, count = re.subn(r"(?m)^" + re.escape(key) + r" = .*?$",
                              lambda _m: key + ' = "' + value + '"',
                              vmx_text)
    assert count == 1, (key, count)

BS = chr(92)
set_value("displayName", "ravynOS Monterey WindowServer framebuffer filter trace")
set_value("serial0.fileName", BS*2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME)
set_value("RemoteDisplay.vnc.port", str(VNC_PORT))
set_value("sata0:0.fileName", SERVICES_SOURCE.name)
set_value("sata0:1.fileName", ".." + BS + PARENT_DIR.name + BS + ROOT_OVERLAY.name)
set_value("nvram", NVRAM.name)
set_value("extendedConfigFile", VM_NAME + ".vmxf")
set_value("vmxstats.filename", VM_NAME + ".scoreboard")
raw_uuid = bytes([0x56, 0x4d]) + uuid.uuid4().bytes[2:]
formatted_uuid = " ".join(f"{b:02x}" for b in raw_uuid[:8]) + "-" + " ".join(f"{b:02x}" for b in raw_uuid[8:])
set_value("uuid.bios", formatted_uuid)
set_value("uuid.location", formatted_uuid)
VMX.write_text(vmx_text)

overlay_info = json.loads(run("qemu-img", "info", "--output=json", ROOT_OVERLAY).stdout)
overlay_check = run("qemu-img", "check", ROOT_OVERLAY)
assert overlay_info.get("backing-filename") == ROOT_PARENT.name
assert (ROOT_PARENT.stat().st_size, ROOT_PARENT.stat().st_mtime_ns) == parent_before
assert 'RemoteDisplay.vnc.port = "' + str(VNC_PORT) + '"' in vmx_text
assert 'ravyn_fbtrace=1' in boot_plist["boot-args"]
assert SERVICES_SOURCE.name in vmx_text and ROOT_OVERLAY.name in vmx_text
assert 'mks.enable3d = "FALSE"' in vmx_text
files = [VMX, NVRAM, VM_DIR / SERVICES_SOURCE.name, ROOT_OVERLAY, PLIST]
report = {
    "status": "PREPARED; not started",
    "vm_name": VM_NAME,
    "vmx": str(VMX),
    "serial_pipe": BS*2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME,
    "vnc_port": VNC_PORT,
    "stock_vmware": True,
    "unlocker_used": False,
    "firmware": "EFI",
    "guest_type": "other-64",
    "vcpus": 4,
    "memory_mib": 4096,
    "svga_3d": False,
    "boot_args": boot_plist["boot-args"],
    "kernel": str(KERNEL),
    "kernel_sha256": sha(KERNEL),
    "kernelcache": str(CACHE),
    "kernelcache_sha256": sha(CACHE),
    "trace_boot_arg": "ravyn_fbtrace=1",
    "root_parent": str(ROOT_PARENT),
    "root_parent_info": parent_info,
    "root_parent_check": parent_check.stdout.strip(),
    "root_overlay": str(ROOT_OVERLAY),
    "root_overlay_info": overlay_info,
    "root_overlay_check": overlay_check.stdout.strip(),
    "services_manifest": services_manifest,
    "inputs": {str(p): sha(p) for p in (VMX_SOURCE, NVRAM_SOURCE, ROOT_PARENT,
                SERVICES_SOURCE, PLIST_SOURCE, CACHE, KERNEL, LOADER)},
    "files": {str(p): {"bytes": p.stat().st_size, "sha256": sha(p)} for p in files},
    "experiment": "Trace IOServiceOpen, filter resolution, framebuffer selectors and client memory mappings on a fresh Monterey COW boot. No shell framebuffer probes.",
}
payload = json.dumps(report, indent=2) + "\n"
REPORT.write_text(payload)
WIN_REPORT.write_text(payload)
print(payload)
