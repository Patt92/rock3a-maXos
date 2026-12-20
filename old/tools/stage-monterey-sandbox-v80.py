#!/usr/bin/env python3
"""Stage the exact Monterey Sandbox donor as an isolated, reproducible bundle."""
from pathlib import Path
import hashlib
import json
import os
import plistlib
import shutil
import tempfile

ROOT = Path("/mnt/build/ravynOS")
DONOR = ROOT / "build/monterey-sandbox-analysis/Sandbox-monterey"
TEMPLATE = ROOT / "build/monterey-yaa-extract-probe-034-v3/System/Library/Extensions/Sandbox.kext/Contents/Info.plist"
DESTINATION = ROOT / "build/apple-sandbox-v80-inputs/Sandbox.kext"
EXPECTED_DONOR = "1a8465056f12799d6de02a5f42836d62411e4bf9edcfc654799fa5a45184f2c1"
EXPECTED_TEMPLATE = "73305b51a9cd7909cfb24ccee4a0a346ce093da0d292796dace9ee27b791a2b1"
REPORT = ROOT / "logs/monterey-sandbox-v80-stage.json"

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def validate(bundle):
    executable = bundle / "Contents/MacOS/Sandbox"
    info_path = bundle / "Contents/Info.plist"
    assert sha256(executable) == EXPECTED_DONOR, "staged Sandbox binary has unexpected bytes"
    info = plistlib.loads(info_path.read_bytes())
    assert info.get("CFBundleIdentifier") == "com.apple.security.sandbox"
    assert info.get("CFBundleVersion") == "300.0"
    assert "com.apple.kpi.dsep" in info.get("OSBundleLibraries", {})
    return info

assert DONOR.is_file() and TEMPLATE.is_file(), "Pinned Monterey Sandbox donor inputs are missing"
assert sha256(DONOR) == EXPECTED_DONOR, "Monterey Sandbox donor hash mismatch"
assert sha256(TEMPLATE) == EXPECTED_TEMPLATE, "Monterey Sandbox Info.plist hash mismatch"
DESTINATION.parent.mkdir(parents=True, exist_ok=True)
if DESTINATION.exists():
    info = validate(DESTINATION)
    outcome = "already_staged_and_verified"
else:
    template_info = plistlib.loads(TEMPLATE.read_bytes())
    assert template_info.get("CFBundleIdentifier") == "com.apple.security.sandbox"
    with tempfile.TemporaryDirectory(prefix=".Sandbox-v80-stage-", dir=DESTINATION.parent) as scratch:
        staged = Path(scratch) / "Sandbox.kext"
        executable = staged / "Contents/MacOS/Sandbox"
        executable.parent.mkdir(parents=True)
        shutil.copyfile(DONOR, executable)
        shutil.copyfile(TEMPLATE, staged / "Contents/Info.plist")
        validate(staged)
        os.rename(staged, DESTINATION)
    info = validate(DESTINATION)
    outcome = "staged"
REPORT.parent.mkdir(parents=True, exist_ok=True)
REPORT.write_text(json.dumps({
    "outcome": outcome,
    "bundle": str(DESTINATION),
    "donor": str(DONOR),
    "donor_sha256": sha256(DONOR),
    "info_plist_template": str(TEMPLATE),
    "info_plist_sha256": sha256(TEMPLATE),
    "bundle_id": info["CFBundleIdentifier"],
    "bundle_version": info["CFBundleVersion"],
    "dependencies": info["OSBundleLibraries"],
    "code_signature": "not copied; executable bytes remain the exact hash-pinned donor"
}, indent=2) + "\n")
print(json.dumps({"outcome": outcome, "report": str(REPORT), "sandbox_sha256": sha256(DESTINATION / "Contents/MacOS/Sandbox")}))
