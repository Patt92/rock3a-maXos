from pathlib import Path
import plistlib
r=Path("/mnt/build/ravynOS")
p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/Info.plist"
j=plistlib.loads(p.read_bytes())
j["OSBundleLibraries"]["com.apple.kpi.private"]="19.0.0"
p.write_bytes(plistlib.dumps(j))
print("Use existing genuine private KPI definitions; no interface symbols added.")
