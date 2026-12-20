#!/usr/bin/env python3
"""Cross-compile ravynOS's IOHIDFamily kernel sources for the ARM64 lab kernel."""
from pathlib import Path
import json
import re
import subprocess
import tempfile

arm = Path(__file__).resolve().parents[1]
root = arm.parent
extensions = root / "src/ravynos/Kernel/Extensions"
source = extensions / "IOHIDFamily"
output = arm / "build/runtime/hid"
output.mkdir(parents=True, exist_ok=True)
reference = json.loads((arm / "logs/hfs-build-commands.json").read_text())
base = next(cmd for cmd in reference if any(v.endswith("/hfs_iokit.cpp") for v in cmd))
base = [v for v in base[:base.index("-DRAVYN_HFS_BUILTIN=1")] if "/pthread" not in v]
base[0] = "/usr/bin/clang++"
sdk = Path(next(v.split("=", 1)[1] for v in base if v.startswith("--sysroot=")))
base += [
    "-std=gnu++17", "-nostdinc++", "-fno-exceptions", "-fno-rtti", "-UMACH_KERNEL_PRIVATE",
    "-D__APPLE_API_PRIVATE=1", "-DPRIVATE", "-DOMITPENDINGKEYCAPS",
    "-DAVAILABILITY_INTERNAL_UNAVAILABLE=__attribute__((unavailable))",
    "-DAVAILABLE_MAC_OS_X_VERSION_10_13_AND_LATER=",
    "-include", str(sdk / "usr/local/include/kernel/os/object.h"),
    "-Wno-c++11-narrowing", "-Wno-elaborated-enum-base", "-Wno-nullability-completeness",
]
for path in (
    source, source / "IOHIDSystem", source / "IOHIDSystem/IOKit/hidsystem",
    source / "IOHIDFamily", extensions / "IOGraphics/IOGraphicsFamily",
):
    base.extend(["-I", str(path)])
parts = (source / "Makefile").read_text().split("SRCS = ", 1)[1].split("CSTD =", 1)[0]
names = re.findall(r"[A-Za-z0-9_/]+\.cpp", parts)
if not names:
    raise SystemExit("No IOHIDFamily C++ sources in Makefile")
commands = []
with (arm / "logs/iohid-embedded-build.log").open("w") as log:
    with tempfile.TemporaryDirectory(prefix="build-", dir=output) as temp:
        objs = []
        for name in names:
            obj = Path(temp) / (Path(name).stem + ".o")
            extra = ["-include", str(source / "IOHIDFamily/IOHIDElement.h")] if name == "IOHIDSystem/IOHIDSystem.cpp" else []
            command = base + extra + ["-c", str(source / name), "-o", str(obj)]
            commands.append(command)
            (arm / "logs/iohid-embedded-commands.json").write_text(json.dumps(commands, indent=2))
            log.write("SOURCE " + name + chr(10))
            log.flush()
            if subprocess.run(command, stdout=log, stderr=subprocess.STDOUT).returncode:
                raise SystemExit("Compile failed: " + name + "; see arm64/logs/iohid-embedded-build.log")
            objs.append(obj)
        archive = Path(temp) / "libiohid_kernel.a"
        subprocess.run(["llvm-ar", "rcs", str(archive), *(str(o) for o in objs)], check=True, stdout=log, stderr=subprocess.STDOUT)
        archive.replace(output / archive.name)
print("Built", len(objs), "embedded ARM64 IOHIDFamily objects", flush=True)
