#!/usr/bin/env python3
"""Build and preserve a uniquely named Monterey dyld-cache diagnostic kernel candidate."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT / "src/ravynos"
KERNEL = ROOT / "build/obj/Kernel/xnu/RELEASE_X86_64/kernel"
CANDIDATE = ROOT / "build/kernel-monterey-dyld-cache-diagnostic-20261022-b"
BACKUP = ROOT / "build/monterey-dyld-cache-diagnostic-artifacts-before-20261022-b"
REPORT = ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-b-kernel-build.json"
DRIVER_LOG = ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-b-kernel-build-driver.log"
COMMAND_FILE = ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-b-kernel-command.txt"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def changed_sources():
    names = set()
    for command in (
        ["git", "diff", "--name-only", "-z"],
        ["git", "diff", "--cached", "--name-only", "-z"],
        ["git", "ls-files", "--others", "--exclude-standard", "-z"],
    ):
        raw = subprocess.check_output(command, cwd=REPO)
        names.update(item.decode() for item in raw.split(b"\0") if item)
    return {name: sha(REPO / name) for name in sorted(names)
            if (REPO / name).is_file()}


assert not CANDIDATE.exists(), f"Refusing to overwrite {CANDIDATE}"
assert not BACKUP.exists(), f"Refusing to overwrite {BACKUP}"
assert not REPORT.exists(), f"Refusing to overwrite {REPORT}"
BACKUP.mkdir(parents=True)
for source, label in (
    (KERNEL, "kernel-before"),
    (ROOT / "logs/kernel-all.log", "kernel-all-before.log"),
    (ROOT / "logs/kernel-all-command.txt", "kernel-all-command-before.txt"),
):
    if source.exists():
        shutil.copy2(source, BACKUP / label)

before = changed_sources()
report = {
    "status": "BUILD RUNNING",
    "command": [sys.executable, str(ROOT / "tools/build-kernel.py"), "all"],
    "candidate": str(CANDIDATE),
    "backup": str(BACKUP),
    "source_hashes_before": before,
}
REPORT.write_text(json.dumps(report, indent=2) + "\n")
COMMAND_FILE.write_text("\n".join(report["command"]) + "\n")
started = time.monotonic()
with DRIVER_LOG.open("w") as log:
    result = subprocess.run(report["command"], cwd=ROOT, stdout=log,
                            stderr=subprocess.STDOUT)
report["build_exit"] = result.returncode
report["elapsed_seconds"] = round(time.monotonic() - started, 3)
after = changed_sources()
report["source_hashes_after"] = after
report["all_changed_sources_stable"] = before == after
report["artifacts"] = {}
for source, target in (
    (ROOT / "logs/kernel-all.log", ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-b-kernel.log"),
    (ROOT / "logs/kernel-all-command.txt", ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-b-kernel-command-full.txt"),
    (DRIVER_LOG, DRIVER_LOG),
    (COMMAND_FILE, COMMAND_FILE),
):
    if source.exists() and source.resolve() != target.resolve():
        shutil.copy2(source, target)
    if target.exists():
        report["artifacts"][str(target)] = {
            "bytes": target.stat().st_size, "sha256": sha(target)
        }

required = [
    "_IOMallocPageableZero",
    "_OSObject_typed_operator_new",
    "_OSObject_typed_operator_delete",
    "_fp_get_pipe_id",
    "_kalloc_data_external",
    "_kalloc_type_impl_external",
    "_kfree_data_external",
    "_kfree_type_impl_external",
    "_proc_fdlist",
    "_proc_parent_audit_token",
    "_proc_starttime",
]
if result.returncode == 0:
    assert KERNEL.is_file(), f"Build passed but no kernel at {KERNEL}"
    shutil.copy2(KERNEL, CANDIDATE)
    symbols = subprocess.check_output(
        ["llvm-nm", "--defined-only", str(CANDIDATE)], text=True)
    defined = {line.split()[-1] for line in symbols.splitlines()
               if line.split()}
    report["required_symbol_definitions"] = {
        symbol: symbol in defined for symbol in required
    }
    symbol_path = ROOT / "logs/monterey-dyld-cache-diagnostic-20261022-b-kernel-symbols.txt"
    symbol_path.write_text(symbols)
    report["artifacts"][str(CANDIDATE)] = {
        "bytes": CANDIDATE.stat().st_size, "sha256": sha(CANDIDATE)
    }
    report["artifacts"][str(symbol_path)] = {
        "bytes": symbol_path.stat().st_size, "sha256": sha(symbol_path)
    }
else:
    report["required_symbol_definitions"] = {}
report["status"] = (
    "BUILD PASS; all KPI implementations defined; native runtime untested"
    if (result.returncode == 0 and report["all_changed_sources_stable"] and
        all(report["required_symbol_definitions"].values()))
    else "BUILD FAILED OR SOURCE CHANGED OR KPI SYMBOL MISSING"
)
REPORT.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({
    "status": report["status"],
    "build_exit": result.returncode,
    "elapsed_seconds": report["elapsed_seconds"],
    "candidate": str(CANDIDATE) if CANDIDATE.exists() else None,
    "backup": str(BACKUP),
    "required_symbol_definitions": report["required_symbol_definitions"],
    "all_changed_sources_stable": report["all_changed_sources_stable"],
}, indent=2), flush=True)
sys.exit(0 if report["status"].startswith("BUILD PASS") else 1)
