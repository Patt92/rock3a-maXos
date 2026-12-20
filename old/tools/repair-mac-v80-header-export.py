from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-before"
p=x/"security/Makefile";shutil.copy2(p,b/"security/Makefile");t=p.read_text();assert "\tmac_policy.h\n" in t;t=t.replace("\tmac_policy.h\n","\tmac_policy.h \\\n\tmac_policy_v80.h\n",1);p.write_text(t)
p=r/"tools/prepare-mac-v80-backport.py";t=p.read_text().replace('"config/MACFramework.exports"]','"config/MACFramework.exports","security/Makefile"]')
needle='files.append("security/mac_policy_v80.h")'
assert needle in t
t=t.replace(needle,'''p=x/"security/Makefile";t=p.read_text();t=t.replace("\\\\tmac_policy.h\\\\n","\\\\tmac_policy.h \\\\\\\\\\\\n\\\\tmac_policy_v80.h\\\\n",1);p.write_text(t)
'''+needle)
p.write_text(t)
shutil.copy2(r/"logs/kernel-all.log",r/"logs/kernel-mac-v80-attempt1.log")
