#!/usr/bin/env python3
"""Cross-compile the in-tree IOStorageFamily for the ARM Recovery kernel."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

arm = Path(__file__).resolve().parents[1]
xnu = arm.parent / "src/ravynos/Kernel/xnu"
source = xnu.parent / "Extensions/IOStorageFamily"
output = arm / "build/runtime/storage"
output.mkdir(parents=True, exist_ok=True)
reference = json.loads((arm / "logs/iohid-embedded-commands.json").read_text())
base = reference[0][:reference[0].index("-c")]
base += [
    "-I", str(source), "-DRAVYN_ARM64_STATIC_IOSTORAGE=1",
    "-Wno-implicit-int-conversion", "-Wno-sign-conversion",
    "-Wno-deprecated-declarations", "-Wno-incompatible-library-redeclaration",
]
names = re.findall(r"[A-Za-z0-9_/]+\.cpp", (source / "Makefile").read_text().split("SRCS =", 1)[1].split("CFLAGS", 1)[0])
if not names:
    raise SystemExit("No IOStorageFamily sources in Makefile")
sources = [source / name for name in names] + [arm / "tools/ravyn-recovery-ram-disk.cpp"]
logpath = arm / "logs/iostorage-embedded-build.log"
with logpath.open("w") as log, tempfile.TemporaryDirectory(prefix="build-", dir=output) as temp:
    objects = []
    commands = []
    for implementation in sources:
        name = implementation.name
        obj = Path(temp) / (implementation.stem + ".o")
        # This legacy source uses register; current XNU headers require C++17.
        extra = ["-Wno-register"] if name == "IOMediaBSDClient.cpp" else []
        cmd = base + extra + ["-c", str(implementation), "-o", str(obj)]
        commands.append(cmd)
        (arm / "logs/iostorage-embedded-commands.json").write_text(json.dumps(commands, indent=2) + "\n")
        print("SOURCE", name, file=log, flush=True)
        if subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT).returncode:
            raise SystemExit(f"Compile failed: {name}; see {logpath}")
        objects.append(obj)
    archive = Path(temp) / "libiostorage_kernel.a"
    subprocess.run(["llvm-ar", "rcs", str(archive), *(str(o) for o in objects)], check=True, stdout=log, stderr=subprocess.STDOUT)
    archive.replace(output / archive.name)
print("Built", len(objects), "ARM64 IOStorageFamily and RAM disk objects", flush=True)
