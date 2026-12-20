#!/usr/bin/env python3
"""Build the Catalina CGL capability probe and prepare its serial upload."""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / "tools/gl-context-matrix.c")
    parser.add_argument("--output", type=Path, default=ROOT / "build/gl-context-matrix")
    parser.add_argument("--metadata", type=Path, default=ROOT / "logs/gl-context-matrix-build.json")
    parser.add_argument("--upload-commands", type=Path, default=ROOT / "logs/gl-context-upload-commands.json")
    args = parser.parse_args()

    toolchain = ROOT / "build/Toolchains/Default.xctoolchain/usr"
    sdk = ROOT / "build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
    host_lib = ROOT / "build/host/lib"
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = str(host_lib) + ":" + str(toolchain / "lib")
    command = [
        str(toolchain / "bin/clang"), "-target", "x86_64-apple-macos10.15",
        "-isysroot", str(sdk), "--ld-path=" + str(toolchain / "bin/ld64"),
        "-Wall", "-Wextra", str(args.source), "-o", str(args.output),
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.metadata.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(command, env=env, text=True, capture_output=True)
    (args.metadata.parent / "gl-context-matrix-build.log").write_text(
        result.stdout + result.stderr
    )
    if result.returncode:
        print(result.stdout + result.stderr, end="")
        return result.returncode

    binary = args.output.read_bytes()
    metadata = {
        "bytes": len(binary),
        "md5": hashlib.md5(binary).hexdigest(),
        "sha256": hashlib.sha256(binary).hexdigest(),
        "source_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(),
        "command": command,
        "LD_LIBRARY_PATH": env["LD_LIBRARY_PATH"],
    }
    args.metadata.write_text(json.dumps(metadata, indent=2) + "\n")

    payload = base64.b64encode(gzip.compress(binary)).decode("ascii")
    commands = ["/bin/rm -f /tmp/gl-context-matrix.b64"]
    commands.extend(
        "echo '" + payload[index:index + 500] + "' >> /tmp/gl-context-matrix.b64"
        for index in range(0, len(payload), 500)
    )
    commands.extend([
        "/usr/bin/base64 -D -i /tmp/gl-context-matrix.b64 | /usr/bin/gzip -dc > /tmp/gl-context-matrix",
        "/sbin/md5 -q /tmp/gl-context-matrix",
    ])
    args.upload_commands.parent.mkdir(parents=True, exist_ok=True)
    args.upload_commands.write_text(json.dumps(commands, indent=2) + "\n")
    print(f"Built {args.output} ({len(binary)} bytes, MD5 {metadata['md5']})")
    print(f"Serial upload instructions: {args.upload_commands}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
