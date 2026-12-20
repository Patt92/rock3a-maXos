#!/usr/bin/env python3
"""Prepare an isolated 4-GiB Monterey CoreDisplay GPUWrangler preference A/B candidate."""
from pathlib import Path
import hashlib, json, re, shutil, subprocess, uuid

ROOT = Path("/mnt/build/ravynOS")
WIN = Path("/mnt/c/Users/Whoever/Documents/ravynOS/vmware")
PARENT = WIN / "monterey-actual-root-cachepath"
VM_NAME = "monterey-core-display-gop-fallback-20261022-u"
VM_DIR = WIN / VM_NAME
BASE = PARENT / "monterey-root-cachepath.vmdk"
PARENT_OVERLAY = PARENT / "monterey-root-launchd-graphical-observer-foreground-multiuser-20261022-r.vmdk"
OVERLAY = PARENT / "monterey-root-core-display-gop-fallback-20261022-u.vmdk"
TEMPLATE_DIR = WIN / "monterey-opendirectory-dyld-trace-inspect-singleuser-20261022-k"
TEMPLATE = TEMPLATE_DIR / "monterey-opendirectory-dyld-trace-inspect-singleuser-20261022-k.vmx"
NVRAM_SOURCE = TEMPLATE_DIR / "monterey-opendirectory-dyld-trace-inspect-singleuser-20261022-k.nvram"
SERVICES_SOURCE = ROOT / "images/services-monterey-private-vnode-alias-singleuser-20261022-d.vmdk"
REPORT = ROOT / "logs/monterey-core-display-gop-fallback-20261022-u-vm.json"
WIN_REPORT = Path("/mnt/c/Users/Whoever/Documents/ravynOS/logs/monterey-core-display-gop-fallback-20261022-u-vm.json")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

for path in (BASE, PARENT_OVERLAY, TEMPLATE, NVRAM_SOURCE, SERVICES_SOURCE):
    assert path.is_file(), f"missing input: {path}"
for path in (VM_DIR, OVERLAY, REPORT, WIN_REPORT):
    assert not path.exists(), f"refusing overwrite: {path}"

base_before = (BASE.stat().st_size, BASE.stat().st_mtime_ns)
parent_before = (PARENT_OVERLAY.stat().st_size, PARENT_OVERLAY.stat().st_mtime_ns)
parent_info = json.loads(subprocess.check_output(["qemu-img", "info", "--output=json", str(PARENT_OVERLAY)], text=True))
assert parent_info["format"] == "vmdk" and parent_info["virtual-size"] == 137438953472
parent_check = subprocess.run(["qemu-img", "check", str(PARENT_OVERLAY)], check=True, capture_output=True, text=True)
subprocess.run(["qemu-img", "create", "-f", "vmdk", "-F", "vmdk", "-b", PARENT_OVERLAY.name, OVERLAY.name],
               cwd=PARENT, check=True, capture_output=True, text=True)
VM_DIR.mkdir()
services = VM_DIR / SERVICES_SOURCE.name
nvram = VM_DIR / f"{VM_NAME}.nvram"
shutil.copy2(SERVICES_SOURCE, services)
shutil.copy2(NVRAM_SOURCE, nvram)
vmx = VM_DIR / f"{VM_NAME}.vmx"
text = TEMPLATE.read_text()

def set_value(key, value):
    global text
    text, count = re.subn(r"(?m)^" + re.escape(key) + r" = .*?$",
                          lambda _m: key + ' = "' + value + '"', text)
    assert count == 1, (key, count)

BS = chr(92)
set_value("displayName", "ravynOS Monterey CoreDisplay GPUWrangler fallback A/B")
set_value("serial0.fileName", BS*2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME)
set_value("RemoteDisplay.vnc.port", "5990")
set_value("numvcpus", "4")
set_value("memsize", "4096")
set_value("sata0:0.fileName", services.name)
set_value("sata0:1.fileName", ".." + BS + "monterey-actual-root-cachepath" + BS + OVERLAY.name)
set_value("nvram", nvram.name)
set_value("extendedConfigFile", VM_NAME + ".vmxf")
set_value("vmxstats.filename", VM_NAME + ".scoreboard")
text = re.sub(r"(?m)^sata0:2\..*\r?\n?", "", text)
raw_uuid = bytes([0x56, 0x4d]) + uuid.uuid4().bytes[2:]
formatted_uuid = " ".join(f"{b:02x}" for b in raw_uuid[:8]) + "-" + " ".join(f"{b:02x}" for b in raw_uuid[8:])
set_value("uuid.bios", formatted_uuid)
set_value("uuid.location", formatted_uuid)
vmx.write_text(text)

overlay_info = json.loads(subprocess.check_output(["qemu-img", "info", "--output=json", str(OVERLAY)], text=True))
assert overlay_info.get("backing-filename") == PARENT_OVERLAY.name
assert 'guestOS = "other-64"' in text and 'firmware = "efi"' in text
assert 'numvcpus = "4"' in text and 'memsize = "4096"' in text and 'mks.enable3d = "FALSE"' in text
assert "sata0:2." not in text and services.name in text and OVERLAY.name in text
assert (BASE.stat().st_size, BASE.stat().st_mtime_ns) == base_before
assert (PARENT_OVERLAY.stat().st_size, PARENT_OVERLAY.stat().st_mtime_ns) == parent_before
overlay_check = subprocess.run(["qemu-img", "check", str(OVERLAY)], check=True, capture_output=True, text=True)
files = [vmx, OVERLAY, services, nvram]
report = {
    "status": "PREPARED; not started",
    "vm_name": VM_NAME,
    "vmx": str(vmx),
    "serial_pipe": BS*2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME,
    "vnc_port": 5990,
    "firmware": "EFI",
    "guest_type": "other-64",
    "vcpus": 4,
    "memory_mib": 4096,
    "svga_3d": False,
    "unlocker_used": False,
    "experiment": "Read com.apple.CoreDisplay useGPUWrangler in single-user; set false only in this COW profile; then observe WindowServer and IOGOPFramebuffer before any user-client probes.",
    "root_base": str(BASE),
    "root_base_size_mtime_unchanged": True,
    "root_parent_overlay": str(PARENT_OVERLAY),
    "root_parent_overlay_info": parent_info,
    "root_parent_overlay_check": parent_check.stdout.strip(),
    "root_overlay": str(OVERLAY),
    "root_overlay_info": overlay_info,
    "root_overlay_check": overlay_check.stdout.strip(),
    "inputs": {str(p): sha(p) for p in (TEMPLATE, NVRAM_SOURCE, SERVICES_SOURCE)},
    "files": {str(p): {"bytes": p.stat().st_size, "sha256": sha(p)} for p in files},
}
payload = json.dumps(report, indent=2) + "\n"
REPORT.write_text(payload)
WIN_REPORT.write_text(payload)
print(payload)
