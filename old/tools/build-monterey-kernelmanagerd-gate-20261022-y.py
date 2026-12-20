#!/usr/bin/env python3
"""Build and preserve an opt-in Monterey kernelmanagerd diagnostic kernel."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, shutil, subprocess, sys, time

ROOT = Path("/mnt/build/ravynOS")
REPO = ROOT / "src/ravynos"
KERNEL = ROOT / "build/obj/Kernel/xnu/RELEASE_X86_64/kernel"
CANDIDATE = ROOT / "build/kernel-monterey-kernelmanagerd-gate-20261022-y"
BACKUP = ROOT / "build/monterey-kernelmanagerd-gate-artifacts-before-20261022-y"
REPORT = ROOT / "logs/monterey-kernelmanagerd-gate-kernel-build-20261022-y.json"
LOG = ROOT / "logs/monterey-kernelmanagerd-gate-kernel-build-20261022-y.log"
COMMAND_FILE = ROOT / "logs/monterey-kernelmanagerd-gate-kernel-command-20261022-y.txt"
SYMBOLS = ROOT / "logs/monterey-kernelmanagerd-gate-kernel-symbols-20261022-y.txt"
SOURCES = [
    REPO / "Kernel/xnu/bsd/kern/kern_mib.c",
    REPO / "Kernel/xnu/libkern/c++/OSKext.cpp",
]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

assert KERNEL.is_file(), f"Missing existing build kernel: {KERNEL}"
assert not any(path.exists() for path in
               (CANDIDATE, BACKUP, REPORT, LOG, COMMAND_FILE, SYMBOLS))
BACKUP.mkdir(parents=True)
shutil.copy2(KERNEL, BACKUP / "kernel-before")
for name in ("kernel-all.log", "kernel-all-command.txt"):
    path = ROOT / "logs" / name
    if path.is_file():
        shutil.copy2(path, BACKUP / (name + ".before"))

source_hashes_before = {str(path.relative_to(REPO)): sha(path) for path in SOURCES}
command = [sys.executable, str(ROOT / "tools/build-kernel.py"), "all"]
COMMAND_FILE.write_text("\n".join(command) + "\n")
report = {
    "status": "BUILD RUNNING",
    "started_utc": datetime.now(timezone.utc).isoformat(),
    "command": command,
    "candidate": str(CANDIDATE),
    "backup": str(BACKUP),
    "source_hashes_before": source_hashes_before,
}
REPORT.write_text(json.dumps(report, indent=2) + "\n")
started = time.monotonic()
with LOG.open("w") as output:
    result = subprocess.run(command, cwd=ROOT, stdout=output,
                            stderr=subprocess.STDOUT)
report["build_exit"] = result.returncode
report["elapsed_seconds"] = round(time.monotonic() - started, 3)
report["source_hashes_after"] = {
    str(path.relative_to(REPO)): sha(path) for path in SOURCES
}
report["sources_stable"] = (
    report["source_hashes_before"] == report["source_hashes_after"])
if result.returncode == 0:
    if not KERNEL.is_file():
        raise RuntimeError("Build passed but kernel output is missing")
    shutil.copy2(KERNEL, CANDIDATE)
    toolchain_bin = ROOT / "build/Toolchains/Default.xctoolchain/usr/bin"
    nm = subprocess.check_output(
        [str(toolchain_bin / "llvm-nm"), "--defined-only", str(CANDIDATE)],
        text=True)
    SYMBOLS.write_text(nm)
    report["sysctl_symbol_present"] = (
        "_sysctl__hw_use_kernelmanagerd" in nm and "___set___sysctl_set_sym_sysctl__hw_use_kernelmanagerd" in nm)
    strings = subprocess.check_output(["strings", str(CANDIDATE)], text=True)
    report["request_trace_strings_present"] = (
        "RAVYN-KEXT-REQUEST" in strings and
        "RAVYN-KEXT-RESULT" in strings)
    report["candidate_bytes"] = CANDIDATE.stat().st_size
    report["candidate_sha256"] = sha(CANDIDATE)
    report["symbols_sha256"] = sha(SYMBOLS)
else:
    report["sysctl_symbol_present"] = False
    report["request_trace_strings_present"] = False
report["status"] = (
    "BUILD PASS; opt-in gate and request tracing linked; runtime pending"
    if (result.returncode == 0 and report["sources_stable"] and
        report["sysctl_symbol_present"] and
        report["request_trace_strings_present"])
    else "BUILD FAILED OR SOURCE/SYMBOL CHECK FAILED; inspect preserved logs")
REPORT.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({
    "status": report["status"],
    "build_exit": result.returncode,
    "elapsed_seconds": report["elapsed_seconds"],
    "candidate": str(CANDIDATE) if CANDIDATE.exists() else None,
    "candidate_sha256": report.get("candidate_sha256"),
    "sources_stable": report["sources_stable"],
    "sysctl_symbol_present": report["sysctl_symbol_present"],
    "request_trace_strings_present": report["request_trace_strings_present"],
}, indent=2), flush=True)
sys.exit(0 if report["status"].startswith("BUILD PASS") else 1)
