#!/usr/bin/env python3
"""Prepare an isolated Monterey VM for dyld shared-cache crash diagnostics."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import uuid

ROOT = Path("/mnt/build/ravynOS")
WINDOWS_VMWARE = Path("/mnt/c/Users/Whoever/Documents/ravynOS/vmware")
VM_PARENT = WINDOWS_VMWARE / "monterey-actual-root-cachepath"
VM_NAME = "monterey-dyld-cache-diagnostic-20261022-d"
VM_DIR = WINDOWS_VMWARE / VM_NAME
OVERLAY_NAME = "monterey-root-dyld-cache-diagnostic-20261022-d.vmdk"
OVERLAY = VM_PARENT / OVERLAY_NAME
BASE = VM_PARENT / "monterey-root-cachepath.vmdk"
NVRAM_SOURCE = VM_PARENT / "monterey-root-cachepath.nvram"
SERVICES_SOURCE = ROOT / "images/services-monterey-dyld-cache-diagnostic-20261022-d.vmdk"
SERVICES_MANIFEST = ROOT / "logs/services-monterey-dyld-cache-diagnostic-20261022-d.json"
UTILS_SOURCE = ROOT / "images/monterey-iokit-userclient-filter-observer-recovered-utils.vmdk"
TEMPLATE = ROOT / "logs/monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k-state/monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k.vmx"
REPORT = ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-d-vm.json"
BS = chr(92)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_copy(source, destination):
    if destination.exists():
        assert sha(destination) == sha(source), f"Existing staged file differs: {destination}"
    else:
        shutil.copy2(source, destination)


assert VM_DIR.exists() == OVERLAY.exists(), "Partial VM preparation requires review"
already_prepared = VM_DIR.exists()
for path in (BASE, NVRAM_SOURCE, SERVICES_SOURCE, SERVICES_MANIFEST, UTILS_SOURCE, TEMPLATE):
    assert path.is_file(), f"Missing input {path}"

manifest = json.loads(SERVICES_MANIFEST.read_text())
cache_sha = sha(ROOT / "images/kernelcache-monterey-dyld-cache-diagnostic-20261022-d-fat")
assert any(key.endswith("kernelcache-monterey-dyld-cache-diagnostic-20261022-d-fat")
           and digest == cache_sha for key, digest in manifest["inputs"].items())
base_stat_before = (BASE.stat().st_size, BASE.stat().st_mtime_ns)
base_info = json.loads(subprocess.check_output(["qemu-img", "info", "--output=json", str(BASE)], text=True))
assert base_info["format"] == "vmdk" and base_info["virtual-size"] == 137438953472
if not already_prepared:
    subprocess.run(["qemu-img", "create", "-f", "vmdk", "-F", "vmdk", "-b", BASE.name, OVERLAY_NAME],
                   cwd=VM_PARENT, check=True, stdout=subprocess.PIPE, text=True)
    VM_DIR.mkdir()

services = VM_DIR / SERVICES_SOURCE.name
utils = VM_DIR / "monterey-dyld-cache-diagnostic-utils.vmdk"
nvram = VM_DIR / (VM_NAME + ".nvram")
vmx = VM_DIR / (VM_NAME + ".vmx")
ensure_copy(SERVICES_SOURCE, services)
ensure_copy(UTILS_SOURCE, utils)
ensure_copy(NVRAM_SOURCE, nvram)
if not vmx.exists():
    current = [TEMPLATE.read_text()]

    def set_value(key, value):
        pattern = r"(?m)^" + re.escape(key) + r" = .*?$"
        changed, count = re.subn(pattern, lambda _m: key + ' = "' + value + '"', current[0])
        assert count == 1, (key, count)
        current[0] = changed

    set_value("displayName", "ravynOS Monterey dyld cache diagnostic")
    set_value("serial0.fileName", BS * 2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME)
    set_value("RemoteDisplay.vnc.port", "5944")
    set_value("numvcpus", "4")
    set_value("memsize", "8192")
    set_value("sata0:0.fileName", services.name)
    set_value("sata0:1.fileName", ".." + BS + "monterey-actual-root-cachepath" + BS + OVERLAY_NAME)
    set_value("sata0:2.fileName", utils.name)
    set_value("nvram", nvram.name)
    set_value("extendedConfigFile", VM_NAME + ".vmxf")
    set_value("vmxstats.filename", VM_NAME + ".scoreboard")
    raw_uuid = uuid.uuid4().bytes
    raw_uuid = bytes([0x56, 0x4d]) + raw_uuid[2:]
    formatted_uuid = " ".join(f"{value:02x}" for value in raw_uuid[:8]) + "-" + " ".join(
        f"{value:02x}" for value in raw_uuid[8:])
    set_value("uuid.bios", formatted_uuid)
    set_value("uuid.location", formatted_uuid)
    vmx.write_text(current[0])

overlay_info = json.loads(subprocess.check_output(["qemu-img", "info", "--output=json", str(OVERLAY)], text=True))
assert overlay_info.get("backing-filename") == BASE.name
vmx_text = vmx.read_text()
assert f'sata0:0.fileName = "{services.name}"' in vmx_text
assert OVERLAY_NAME in vmx_text
assert 'numvcpus = "4"' in vmx_text and 'memsize = "8192"' in vmx_text
assert 'RemoteDisplay.vnc.port = "5944"' in vmx_text
assert 'serial0.fileName = "' + BS * 2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME + '"' in vmx_text
assert (BASE.stat().st_size, BASE.stat().st_mtime_ns) == base_stat_before
files = [vmx, OVERLAY, services, utils, nvram]
report = {
    "status": "PREPARED; native runtime untested",
    "vmx": str(vmx),
    "root_overlay": str(OVERLAY),
    "root_overlay_info": overlay_info,
    "root_base": str(BASE),
    "root_base_metadata_before_after_equal": True,
    "root_base_size": BASE.stat().st_size,
    "root_base_mtime_ns": BASE.stat().st_mtime_ns,
    "efi_source": str(SERVICES_SOURCE),
    "efi_source_sha256": sha(SERVICES_SOURCE),
    "kernel_candidate_sha256": sha(ROOT / "build/kernel-monterey-dyld-cache-diagnostic-20261022-c"),
    "kernelcache_sha256": cache_sha,
    "serial_pipe": BS * 2 + "." + BS + "pipe" + BS + "ravynos-" + VM_NAME,
    "vnc_port": 5944,
    "vmx_settings": {"guestOS": "other-64", "firmware": "efi", "numvcpus": 4, "memsize_mb": 8192},
    "files": {str(path): {"bytes": path.stat().st_size, "sha256": sha(path)} for path in files},
}
REPORT.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
