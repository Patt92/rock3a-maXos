#!/usr/bin/env python3
"""Build the experimental packed IOSurface service for ARM Recovery."""
import json
from pathlib import Path
import subprocess
import tempfile

arm = Path(__file__).resolve().parents[1]
output = arm / "build/runtime/iosurface"
output.mkdir(parents=True, exist_ok=True)
reference = json.loads((arm / "logs/iohid-embedded-commands.json").read_text())
base = reference[0]
base = base[:base.index("-c")]
with (arm / "logs/iosurface-embedded-build.log").open("w") as log:
    with tempfile.TemporaryDirectory(prefix="build-", dir=output) as temp:
        objects = []
        for source in ["iosurface-arm64.cpp", "iomobile-framebuffer-arm64.cpp"]:
            obj = Path(temp) / (Path(source).stem + ".o")
            cmd = base + ["-c", str(arm / "tools" / source), "-o", str(obj)]
            result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
            if result.returncode:
                raise SystemExit(source + " compilation failed. See arm64/logs/iosurface-embedded-build.log")
            objects.append(str(obj))
        archive = Path(temp) / "libiosurface_kernel.a"
        subprocess.run(["llvm-ar", "rcs", str(archive)] + objects, check=True, stdout=log, stderr=subprocess.STDOUT)
        archive.replace(output / archive.name)
print("Built experimental ARM64 IOSurfaceRoot", flush=True)
