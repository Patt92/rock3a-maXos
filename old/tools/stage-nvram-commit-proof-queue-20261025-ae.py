from pathlib import Path
import json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
q=[{'id':'nvram_committed_cold_read_only','command':'echo NVRAM_COLD_COMMITTED_READ_WITHOUT_WRITE; /usr/sbin/nvram prev-lang:kbd'}, {'id':'nvram_committed_cold_boot_identity','command':'/usr/sbin/sysctl kern.bootsessionuuid kern.boottime hw.optional.avx1_0 hw.optional.avx2_0; /bin/ps -axo pid,comm'}, {'id':'nvram_committed_cold_native_halt','command':"/usr/sbin/nvram prev-lang:kbd | /usr/bin/grep -E 'en-US:0$' && /bin/sync && echo AE_NVRAM_PERSISTENCE_VERIFIED && /sbin/shutdown -h now"}]
(w/'build/nvram-commit-proof-20261025-ae-commands.json').write_text(json.dumps(q,indent=2)+'\n')
