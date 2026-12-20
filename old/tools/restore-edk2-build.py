#!/usr/bin/env python3
"""Restore omitted EDK2 build sources, verifying pinned Git blob identities."""
from pathlib import Path
import hashlib, json, urllib.request
root = Path(__file__).resolve().parent.parent
meta = json.loads((root / "logs/edk2-build-source.json").read_text())
for entry in meta["files"]:
    target = root / "src/efiloader" / entry["path"]
    data = target.read_bytes() if target.is_file() else urllib.request.urlopen(entry["download_url"]).read()
    actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    assert actual == entry["sha"], (target, actual, entry["sha"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    print("Verified", entry["path"], actual)
