#!/usr/bin/env python3
"""Prepare an isolated Monterey kernelmanagerd handshake diagnostic VM."""
from pathlib import Path
import hashlib, json, plistlib, re, shutil, subprocess, uuid

ROOT = Path("/mnt/build/ravynOS")
WIN = Path("/mnt/c/Users/Whoever/Documents/ravynOS/vmware")
PARENT = WIN / "monterey-actual-root-cachepath"
SOURCE_VM = WIN / "monterey-windowserver-sample-20261022-w"
NAME = "monterey-kernelmanagerd-legacy-adapter-20261022-a"
VM_DIR = WIN / NAME
VMX_SOURCE = SOURCE_VM / "monterey-windowserver-sample-20261022-w.vmx"
NVRAM_SOURCE = SOURCE_VM / "monterey-windowserver-sample-20261022-w.nvram"
ROOT_PARENT = PARENT / "monterey-root-monterey-windowserver-sample-20261022-w.vmdk"
ROOT_OVERLAY = PARENT / f"monterey-root-{NAME}.vmdk"
SERVICES_SOURCE = ROOT / "images/services-monterey-kernelmanagerd-legacy-adapter-20261022-a.vmdk"
SERVICES = VM_DIR / SERVICES_SOURCE.name
NVRAM = VM_DIR / f"{NAME}.nvram"
VMX = VM_DIR / f"{NAME}.vmx"
REPORT = ROOT / f"logs/{NAME}-vm.json"
WIN_REPORT = Path("/mnt/c/Users/Whoever/Documents/ravynOS/logs") / f"{NAME}-vm.json"
PLIST_SOURCE = ROOT / "build/monterey-runningboard-singleuser-20261022-g.plist"
PLIST = ROOT / f"build/{NAME}.plist"
CACHE = ROOT / "images/kernelcache-monterey-kernelmanagerd-legacy-adapter-20261022-fat"
LOADER = ROOT / "build/monterey-root-paniclog-BOOTX64.EFI"
EFI_NAME = f"services-{NAME}"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(*args, cwd=None):
    return subprocess.run(list(map(str, args)), cwd=cwd, check=True,
                          capture_output=True, text=True)

for path in (VMX_SOURCE, NVRAM_SOURCE, ROOT_PARENT,
             PLIST_SOURCE, CACHE, LOADER):
    assert path.is_file(), f"missing input: {path}"
for path in (VM_DIR, ROOT_OVERLAY, REPORT, WIN_REPORT):
    assert not path.exists(), f"refusing overwrite: {path}"
source_vmx = VMX_SOURCE.read_text()
assert 'guestOS = "other-64"' in source_vmx and 'firmware = "efi"' in source_vmx
assert 'mks.enable3d = "FALSE"' in source_vmx
assert 'numvcpus = "4"' in source_vmx and 'memsize = "4096"' in source_vmx
parent_before = (ROOT_PARENT.stat().st_size, ROOT_PARENT.stat().st_mtime_ns)
parent_check = run("qemu-img", "check", ROOT_PARENT)
parent_info = json.loads(run("qemu-img", "info", "--output=json", ROOT_PARENT).stdout)
assert parent_info["format"] == "vmdk" and parent_info["virtual-size"] == 137438953472

boot_plist = plistlib.loads(PLIST_SOURCE.read_bytes())
boot_args = boot_plist["boot-args"].split()
boot_args = [arg for arg in boot_args if arg != "-s"]
assert "kernelmanagerd=1" not in boot_args
boot_args.extend(["kernelmanagerd=1", "kernelmanagerd_legacy=1"])
boot_plist["boot-args"] = " ".join(boot_args)
expected_plist = plistlib.dumps(boot_plist, fmt=plistlib.FMT_XML)
if PLIST.exists():
    assert PLIST.read_bytes() == expected_plist, f"existing plist differs: {PLIST}"
else:
    PLIST.write_bytes(expected_plist)
if not SERVICES_SOURCE.exists():
    run("python3", ROOT / "tools/build-efi-image.py",
        "--loader", LOADER, "--cache", CACHE,
        "--plist", PLIST, "--name", EFI_NAME)
services_manifest = json.loads((ROOT / "logs" / (EFI_NAME + ".json")).read_text())
assert Path(services_manifest["image"]).is_file()
assert Path(services_manifest["image"]) == SERVICES_SOURCE
assert services_manifest["inputs"][str(CACHE)] == sha(CACHE)
assert services_manifest["inputs"][str(PLIST)] == sha(PLIST)

run("qemu-img", "create", "-f", "vmdk", "-F", "vmdk",
    "-b", ROOT_PARENT.name, ROOT_OVERLAY.name, cwd=PARENT)
VM_DIR.mkdir()
shutil.copy2(SERVICES_SOURCE, SERVICES)
shutil.copy2(NVRAM_SOURCE, NVRAM)

vmx_text = source_vmx
def set_value(key, value):
    global vmx_text
    vmx_text, count = re.subn(r"(?m)^" + re.escape(key) + r" = .*?$",
                              lambda _m: key + ' = "' + value + '"',
                              vmx_text)
    assert count == 1, (key, count)

BS = chr(92)
set_value("displayName", "ravynOS Monterey kernelmanagerd legacy codeless adapter diagnostic")
set_value("serial0.fileName", BS*2 + "." + BS + "pipe" + BS + "ravynos-" + NAME)
set_value("RemoteDisplay.vnc.port", "5994")
set_value("sata0:0.fileName", SERVICES.name)
set_value("sata0:1.fileName", ".." + BS + PARENT.name + BS + ROOT_OVERLAY.name)
set_value("nvram", NVRAM.name)
set_value("extendedConfigFile", NAME + ".vmxf")
set_value("vmxstats.filename", NAME + ".scoreboard")
raw_uuid = bytes([0x56, 0x4d]) + uuid.uuid4().bytes[2:]
formatted_uuid = " ".join(f"{b:02x}" for b in raw_uuid[:8]) + "-" + " ".join(f"{b:02x}" for b in raw_uuid[8:])
set_value("uuid.bios", formatted_uuid)
set_value("uuid.location", formatted_uuid)
VMX.write_text(vmx_text)

overlay_info = json.loads(run("qemu-img", "info", "--output=json", ROOT_OVERLAY).stdout)
overlay_check = run("qemu-img", "check", ROOT_OVERLAY)
assert overlay_info.get("backing-filename") == ROOT_PARENT.name
assert (ROOT_PARENT.stat().st_size, ROOT_PARENT.stat().st_mtime_ns) == parent_before
assert 'serial0.fileName = "' + BS*2 + "." + BS + "pipe" + BS + "ravynos-" + NAME + '"' in vmx_text
assert 'RemoteDisplay.vnc.port = "5994"' in vmx_text
assert SERVICES.name in vmx_text and ROOT_OVERLAY.name in vmx_text
assert "mks.enable3d = \"FALSE\"" in vmx_text
report = {
    "status": "PREPARED; not started",
    "vm_name": NAME,
    "vmx": str(VMX),
    "serial_pipe": BS*2 + "." + BS + "pipe" + BS + "ravynos-" + NAME,
    "vnc_port": 5994,
    "stock_vmware": True,
    "unlocker_used": False,
    "firmware": "EFI",
    "guest_type": "other-64",
    "vcpus": 4,
    "memory_mib": 4096,
    "svga_3d": False,
    "boot_args": boot_plist["boot-args"],
    "root_parent": str(ROOT_PARENT),
    "root_parent_info": parent_info,
    "root_parent_check": parent_check.stdout.strip(),
    "root_overlay": str(ROOT_OVERLAY),
    "root_overlay_info": overlay_info,
    "root_overlay_check": overlay_check.stdout.strip(),
    "services_manifest": services_manifest,
    "inputs": {str(p): sha(p) for p in (VMX_SOURCE, NVRAM_SOURCE,
                ROOT_PARENT, SERVICES_SOURCE, PLIST_SOURCE, CACHE, LOADER)},
    "files": {str(p): {"bytes": p.stat().st_size, "sha256": sha(p)}
              for p in (VMX, NVRAM, SERVICES, PLIST)},
    "experiment": "Expose read-only hw.use_kernelmanagerd only for this boot, capture Monterey kernelmanagerd requests, and verify the IOKit startup sentinel and WindowServer transition.",
}
payload = json.dumps(report, indent=2) + "\n"
REPORT.write_text(payload)
WIN_REPORT.write_text(payload)
print(payload)
