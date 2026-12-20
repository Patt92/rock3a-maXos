#!/usr/bin/env python3
"""Build a separate VNC-enabled QEMU for the ARM64 framebuffer experiment."""
from pathlib import Path
import hashlib
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
qemu_source = root / "arm64/tools/qemu-source"
build = root / "arm64/build/qemu-pi5-display"
logs = root / "arm64/logs"
if build.exists() and (build / "config.status").exists():
    raise SystemExit(f"Refusing to reconfigure existing build: {build}")
build.mkdir(parents=True, exist_ok=True)
configure = [
    str(qemu_source / "configure"),
    "--target-list=aarch64-softmmu",
    "--disable-werror",
    "--disable-docs",
    "--disable-gtk",
    "--disable-sdl",
    "--enable-vnc",
    "--disable-opengl",
    "--disable-curl",
    "--disable-slirp",
    "--disable-capstone",
    "--disable-debug-info",
]
with (logs / "qemu-pi5-display-configure.log").open("w") as stream:
    result = subprocess.run(configure, cwd=build, stdout=stream, stderr=subprocess.STDOUT)
if result.returncode:
    raise SystemExit(f"QEMU configure failed; see {logs / 'qemu-pi5-display-configure.log'}")
with (logs / "qemu-pi5-display-build.log").open("w") as stream:
    result = subprocess.run(["ninja", "-j6", "qemu-system-aarch64"], cwd=build,
                            stdout=stream, stderr=subprocess.STDOUT)
if result.returncode:
    raise SystemExit(f"QEMU build failed; see {logs / 'qemu-pi5-display-build.log'}")
binary = build / "qemu-system-aarch64"
digest = hashlib.sha256(binary.read_bytes()).hexdigest()
print(f"Built {binary}")
print(f"SHA256 {digest}")
print(subprocess.check_output([str(binary), "--version"], text=True).strip())
print(subprocess.check_output([str(binary), "-display", "help"], text=True).strip())
