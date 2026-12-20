from pathlib import Path
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
t=p.read_text().replace('#include <security/mac_policy_v80.h>','#include <sys/kernel_types.h>\n#include <security/mac_policy_v80.h>')
p.write_text(t)
