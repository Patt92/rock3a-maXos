#!/usr/bin/env python3
"""Build a unique Monterey Sandbox v80 kernel candidate while preserving the prior outputs."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import shutil
import subprocess
import sys
import time

ROOT = Path("/mnt/build/ravynOS")
REPO = ROOT / "src/ravynos"
CANDIDATE = ROOT / "build/kernel-monterey-sandbox-v80"
REPORT = ROOT / "logs/monterey-sandbox-v80-kernel-build.json"
BACKUP = ROOT / "build" / ("monterey-sandbox-v80-artifacts-before-" +
    datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
KERNEL = ROOT / "build/obj/Kernel/xnu/RELEASE_X86_64/kernel"
STANDARD_LOG = ROOT / "logs/kernel-all.log"
STANDARD_COMMAND = ROOT / "logs/kernel-all-command.txt"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def changed_sources():
    names = set()
    for cmd in (
        ["git", "diff", "--name-only", "-z"],
        ["git", "diff", "--cached", "--name-only", "-z"],
        ["git", "ls-files", "--others", "--exclude-standard", "-z"],
    ):
        raw = subprocess.check_output(cmd, cwd=REPO)
        names.update(item.decode() for item in raw.split(b"\0") if item)
    return {name: sha(REPO / name) for name in sorted(names)
            if (REPO / name).is_file()}

assert not CANDIDATE.exists(), f"Refusing to overwrite {CANDIDATE}"
assert not BACKUP.exists(), f"Backup path already exists: {BACKUP}"
BACKUP.mkdir(parents=True)
for path in (KERNEL, STANDARD_LOG, STANDARD_COMMAND):
    if path.exists():
        shutil.copy2(path, BACKUP / path.name)
before = changed_sources()
report = {
    "status": "BUILD RUNNING",
    "candidate": str(CANDIDATE),
    "backup": str(BACKUP),
    "command": ["python3", "tools/build-kernel.py", "all"],
    "source_hashes_before": before,
}
REPORT.write_text(json.dumps(report, indent=2) + "\n")
started = time.monotonic()
driver_log = ROOT / "logs/monterey-sandbox-v80-kernel-build-driver.log"
with driver_log.open("w") as log:
    result = subprocess.run(report["command"], cwd=ROOT, stdout=log,
                            stderr=subprocess.STDOUT)
report["build_exit"] = result.returncode
report["elapsed_seconds"] = round(time.monotonic() - started, 3)
after = changed_sources()
report["source_hashes_after"] = after
report["all_changed_sources_stable"] = before == after
report["artifacts"] = {}
for source, name in (
    (STANDARD_LOG, "monterey-sandbox-v80-kernel.log"),
    (STANDARD_COMMAND, "monterey-sandbox-v80-kernel-command.txt"),
    (driver_log, "monterey-sandbox-v80-kernel-build-driver.log"),
):
    if source.exists():
        target = ROOT / "logs" / name
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        report["artifacts"][str(target)] = {
            "bytes": target.stat().st_size, "sha256": sha(target)
        }
if result.returncode == 0:
    assert KERNEL.is_file(), f"Build passed but no kernel at {KERNEL}"
    shutil.copy2(KERNEL, CANDIDATE)
    symbols = subprocess.check_output(
        ["llvm-nm", "--defined-only", str(CANDIDATE)], text=True)
    symbol_path = ROOT / "logs/monterey-sandbox-v80-kernel-symbols.txt"
    symbol_path.write_text(symbols)
    report["artifacts"][str(CANDIDATE)] = {
        "bytes": CANDIDATE.stat().st_size, "sha256": sha(CANDIDATE)
    }
    report["artifacts"][str(symbol_path)] = {
        "bytes": symbol_path.stat().st_size, "sha256": sha(symbol_path)
    }
    expected = [
        "mac_policy_register_v80",
        "mach_msg_filter_register_callback",
        "proc_set_syscall_filter_callbacks",
        "proc_set_syscall_filter_index",
    ]
    report["required_symbols"] = {
        name: any(line.split()[-1:] and line.split()[-1].lstrip("_") == name
                   for line in symbols.splitlines())
        for name in expected
    }
else:
    report["required_symbols"] = {}
report["status"] = (
    "BUILD PASS; native runtime untested"
    if (result.returncode == 0 and report["all_changed_sources_stable"] and
        all(report["required_symbols"].values()))
    else "BUILD FAILED OR SOURCE CHANGED"
)
REPORT.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({
    "status": report["status"],
    "build_exit": result.returncode,
    "elapsed_seconds": report["elapsed_seconds"],
    "candidate": str(CANDIDATE) if CANDIDATE.exists() else None,
    "backup": str(BACKUP),
    "required_symbols": report["required_symbols"],
    "all_changed_sources_stable": report["all_changed_sources_stable"],
}, indent=2), flush=True)
sys.exit(0 if report["status"].startswith("BUILD PASS") else 1)
