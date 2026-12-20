#!/usr/bin/env python3
"""Build arm-bigsur-installed-boot-01 profile for cold booting installed macOS Big Sur from target disk."""
from pathlib import Path
import hashlib
import json
import shutil
import struct

ROOT = Path("/mnt/build/ravynOS")
ARM = ROOT / "arm64"
IMAGES = ARM / "images"
SOURCE = IMAGES / "arm-recovery-installer-01"
DEST = IMAGES / "arm-bigsur-installed-boot-01"

DEST.mkdir(parents=True, exist_ok=True)

# Copy common files
for fname in [
    "kernel.arm64.macho",
    "kernel-memory.bin",
    "handoff.S",
    "handoff.o",
    "handoff.elf",
    "handoff.img",
    "device-tree.bin",
]:
    src_f = SOURCE / fname
    dst_f = DEST / fname
    shutil.copyfile(src_f, dst_f)
    print(f"Copied {fname}")

# Generate boot-args.bin
orig_boot_args = bytearray((SOURCE / "boot-args.bin").read_bytes())
assert len(orig_boot_args) == 736

# Command line
cmdline = (
    b"-v debug=0x14e serial=3 kprintf=1 cpus=1 keepsyms=1 "
    b"ravyn_rootless_compat=1 ravyn_taskgated_bootstrap=1 "
    b"ravyn_recovery_storage_lookup=1 ravyn_recovery_ram_disk=1 "
    b"rvn_kpac=1 rvn_nd=3 ravyn_arm64e=1 ravyn_user_fault=1 rd=disk0s2"
)
assert len(cmdline) < 608
# Clear existing cmdline buffer
orig_boot_args[108:108+608] = b"\x00" * 608
orig_boot_args[108:108+len(cmdline)] = cmdline

dst_boot_args = DEST / "boot-args.bin"
dst_boot_args.write_bytes(orig_boot_args)
print(f"Created boot-args.bin with cmdline: {cmdline.decode()}")

# Read source inputs.json
src_inputs = json.loads((SOURCE / "inputs.json").read_text())

# Prepare file hashes
file_hashes = {}
for f in DEST.iterdir():
    if f.is_file() and f.name != "inputs.json":
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        file_hashes[f.name] = h

dest_inputs = {
    "status": "prepared real kernel; installed system cold boot",
    "machine": src_inputs["machine"],
    "cpu": src_inputs["cpu"],
    "ram_bytes": src_inputs["ram_bytes"],
    "darwin_managed_ram_bytes": src_inputs["darwin_managed_ram_bytes"],
    "kernel_sha256": file_hashes["kernel.arm64.macho"],
    "kernel_pa": src_inputs["kernel_pa"],
    "entry_pa": src_inputs["entry_pa"],
    "boot_args_pa": src_inputs["boot_args_pa"],
    "dt_pa": src_inputs["dt_pa"],
    "top_of_kernel_data": src_inputs["top_of_kernel_data"],
    "segments": src_inputs["segments"],
    "files": file_hashes,
    "emulated_pointer": src_inputs["emulated_pointer"],
    "recovery_disk": True,
    "framebuffer": src_inputs["framebuffer"],
    "platform_uuid": src_inputs["platform_uuid"],
    "aux_ramdisks": [],
    "os_environment": "installed_os",
    "cpu_override": src_inputs["cpu_override"],
    "arm64e_optin": src_inputs.get("arm64e_optin", True)
}

(DEST / "inputs.json").write_text(json.dumps(dest_inputs, indent=2) + "\n")
print("Wrote inputs.json")
