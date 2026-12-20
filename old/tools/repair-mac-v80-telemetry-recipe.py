from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/prepare-mac-v80-telemetry.py"
s=p.read_text(encoding="utf-8-sig").replace('edit("config/MACFramework.exports","_mac_schedule_userret","_mac_schedule_userret\\n_mac_schedule_telemetry")','edit("config/MACFramework.exports","_mac_policy_register_v80","_mac_policy_register_v80\\n_mac_schedule_telemetry")')
p.write_text(s)
b=r/"build/monterey-mac-v80-telemetry-before"
for p in b.rglob("*"):
 if p.is_file():shutil.copy2(p,r/"src/ravynos/Kernel/xnu"/p.relative_to(b))
b.rename(r/"build/monterey-mac-v80-telemetry-attempt1-before")
