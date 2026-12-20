from pathlib import Path
import shutil,re
r=Path("/mnt/build/ravynOS");d=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe"
w=r/"build/mac-v80-probe-v1";w.mkdir(exist_ok=True)
shutil.copy2(d/"RavynMacPolicyProbe.cpp",w/"RavynMacPolicyProbe.cpp")
shutil.copy2(r/"build/obj/RavynMacPolicyProbe/RavynMacPolicyProbe.kext/Contents/MacOS/RavynMacPolicyProbe",w/"RavynMacPolicyProbe")
p=d/"RavynMacPolicyProbe.cpp";t=p.read_text()
t=re.sub(r"\binitialized\b","probe_initialized",t);t=re.sub(r"\bdestroyed\b","probe_destroyed",t)
t=t.replace("probe_initialized=%d","initialized=%d").replace("probe_destroyed=%d","destroyed=%d")
p.write_text(t)
