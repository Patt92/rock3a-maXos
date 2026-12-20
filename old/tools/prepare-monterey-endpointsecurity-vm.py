#!/usr/bin/env python3
"""Prepare a disposable Monterey multiuser VM for the EndpointSecurity KPI candidate."""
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
VM_NAME = "monterey-endpoint-kpis-20261022-a"
VM_DIR = WINDOWS_VMWARE / VM_NAME
OVERLAY_NAME = "monterey-root-endpoint-kpis-20261022-a.vmdk"
OVERLAY = VM_PARENT / OVERLAY_NAME
BASE = VM_PARENT / "monterey-root-cachepath.vmdk"
NVRAM_SOURCE = VM_PARENT / "monterey-root-cachepath.nvram"
SERVICES_SOURCE = ROOT / "images/services-monterey-endpoint-kpis-multiuser-20261022-a.vmdk"
SERVICES_MANIFEST = ROOT / "logs/services-monterey-endpoint-kpis-multiuser-20261022-a.json"
UTILS_SOURCE = ROOT / "images/monterey-iokit-userclient-filter-observer-recovered-utils.vmdk"
TEMPLATE = ROOT / "logs/monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k-state/monterey-sandbox-v80-instrumented-endpointsecurity-multiuser-20261022-k.vmx"
REPORT = ROOT / "logs/monterey-endpoint-kpis-vm.json"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

assert VM_DIR.exists() == OVERLAY.exists(), "Partial VM preparation requires review"
already_prepared = VM_DIR.exists()
for path in (BASE, NVRAM_SOURCE, SERVICES_SOURCE, UTILS_SOURCE, TEMPLATE, SERVICES_MANIFEST):
    assert path.is_file(), f"Missing input {path}"
manifest = json.loads(SERVICES_MANIFEST.read_text())
expected_cache = "4517d723f3dcf3acf7ab3ff0fa7334fefde2fac1b7ebdd0156aa8508cb7f891d"
assert any(key.endswith("images/kernelcache-monterey-endpoint-kpis-20261022-a-fat") and digest == expected_cache for key, digest in manifest["inputs"].items())
base_stat_before = (BASE.stat().st_size, BASE.stat().st_mtime_ns)
base_info = json.loads(subprocess.check_output(
    ["qemu-img", "info", "--output=json", str(BASE)], text=True))
assert base_info["format"] == "vmdk" and base_info["virtual-size"] == 137438953472

services = VM_DIR / "services-monterey-endpoint-kpis-multiuser-20261022-a.vmdk"
utils = VM_DIR / "monterey-endpoint-kpis-utils.vmdk"
nvram = VM_DIR / (VM_NAME + ".nvram")
vmx = VM_DIR / (VM_NAME + ".vmx")
if not already_prepared:
    subprocess.run(["qemu-img", "create", "-f", "vmdk", "-F", "vmdk",
                    "-b", BASE.name, OVERLAY_NAME], cwd=VM_PARENT, check=True,
                   stdout=subprocess.PIPE, text=True)
    VM_DIR.mkdir()
    shutil.copy2(SERVICES_SOURCE, services)
    shutil.copy2(UTILS_SOURCE, utils)
    shutil.copy2(NVRAM_SOURCE, nvram)
    current = [TEMPLATE.read_text()]

    def set_value(key, value):
        pattern = r"(?m)^" + re.escape(key) + r" = .*?$"
        changed, count = re.subn(
            pattern, lambda _m: key + ' = "' + value + '"', current[0])
        assert count == 1, (key, count)
        current[0] = changed

    set_value("displayName", "ravynOS Monterey EndpointSecurity KPI integration test")
    set_value("serial0.fileName", r"\\.\pipe\ravynos-" + VM_NAME)
    set_value("RemoteDisplay.vnc.port", "5943")
    set_value("numvcpus", "4")
    set_value("memsize", "8192")
    set_value("sata0:0.fileName", services.name)
    set_value("sata0:1.fileName", "..\\monterey-actual-root-cachepath\\" + OVERLAY_NAME)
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
else:
    assert all(path.is_file() for path in (services, utils, nvram, vmx))
    assert sha(services) == sha(SERVICES_SOURCE)
    assert sha(utils) == sha(UTILS_SOURCE)
    assert sha(nvram) == sha(NVRAM_SOURCE)

overlay_info = json.loads(subprocess.check_output(
    ["qemu-img", "info", "--output=json", str(OVERLAY)], text=True))
assert overlay_info.get("backing-filename") == BASE.name
vmx_text = vmx.read_text()
assert f'sata0:0.fileName = "{services.name}"' in vmx_text
assert OVERLAY_NAME in vmx_text
assert 'numvcpus = "4"' in vmx_text and 'memsize = "8192"' in vmx_text
assert 'RemoteDisplay.vnc.port = "5943"' in vmx_text
assert (BASE.stat().st_size, BASE.stat().st_mtime_ns) == base_stat_before

files = [vmx, OVERLAY, services, utils, nvram]
report = {
    "status": "PREPARED; native runtime untested",
    "reused_existing_preparation": already_prepared,
    "vmx": str(vmx),
    "root_overlay": str(OVERLAY),
    "root_overlay_info": overlay_info,
    "root_base": str(BASE),
    "root_base_metadata_before_after_equal": True,
    "root_base_size": BASE.stat().st_size,
    "root_base_mtime_ns": BASE.stat().st_mtime_ns,
    "efi_source": str(SERVICES_SOURCE),
    "efi_source_sha256": sha(SERVICES_SOURCE),
    "kernel_candidate_sha256": hashlib.sha256(
        (ROOT / "build/kernel-monterey-endpoint-kpis-20261022-a").read_bytes()).hexdigest(),
    "kernelcache_sha256": expected_cache,
    "serial_pipe": r"\\.\pipe\ravynos-" + VM_NAME,
    "vnc_port": 5943,
    "vmx_settings": {"guestOS": "other-64", "firmware": "efi",
                     "numvcpus": 4, "memsize_mb": 8192},
    "files": {str(path): {"bytes": path.stat().st_size, "sha256": sha(path)}
              for path in files},
}
REPORT.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
