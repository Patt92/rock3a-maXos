from pathlib import Path
import shutil
r = Path('/mnt/build/ravynOS')
p = r/'src/ravynos/Kernel/xnu/osfmk/kern/zalloc.h'
s = p.read_text()
a = 'extern zone_t zone_create(const char *, vm_size_t, zone_create_flags_t);'
b = 'extern void kern_os_zfree(zone_t, void *, vm_size_t);'
assert s.count(a) == s.count(b) == 1
s = s.replace(a, '__BEGIN_DECLS\n' + a).replace(b, b + '\n__END_DECLS')
p.write_text(s)
shutil.copy2(r/'logs/kernel-all.log', r/'logs/iosurface302-kernel-build-attempt2-20261023.log')
