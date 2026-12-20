from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp";s=p.read_text();assert s.count("{0},null,")==17;s=s.replace("{0},null,","{0},NULL,");p.write_text(s)
p=r/"tools/extend-monterey-iokit-allocator-probe.py";s=p.read_text().replace('q=lambda s:json.dumps(s)','q=lambda s:"NULL" if s is None else json.dumps(s)');p.write_text(s)
shutil.copy2(r/"logs/monterey-iokit-allocator-kext-build.log",r/"logs/monterey-iokit-allocator-kext-attempt1.log")