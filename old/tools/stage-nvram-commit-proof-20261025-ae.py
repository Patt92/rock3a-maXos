from pathlib import Path
import ast,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
s=(w/'tools/install-monterey-native-efi-nvram-20261025-ae.py').read_text()
start=s.index('commands=[')
needle="stream.write(b'exit\\r')"
end=s.index(needle,start)+len(needle)
commands=["/bin/echo NVRAM_COLD_COMMITTED_READ_WITHOUT_WRITE; /usr/sbin/nvram prev-lang:kbd | /usr/bin/grep -E 'en-US:0$'",'/usr/sbin/sysctl kern.bootsessionuuid kern.boottime hw.optional.avx1_0 hw.optional.avx2_0','/usr/bin/stat -f "BOOT_MARKER %N inode=%i bytes=%z mtime=%m owner=%u:%g" /private/var/run/com.apple.logind.didRunThisBoot']
s=s[:start]+'commands = '+repr(commands)+"\nfor c in commands:\n if command(c,90):raise RuntimeError('cold persistence check failed: '+c[:100])\ncommand('/bin/sync; echo AE_NVRAM_PERSISTENCE_VERIFIED; /sbin/shutdown -h now',90)"+s[end:]
ast.parse(s)
p=Path('tools/install-nvram-commit-proof-20261025-ae.py');(w/p).write_text(s);shutil.copy2(w/p,r/p)
(w/'build/nvram-commit-proof-20261025-ae-commands.json').write_text('[]\n')
print('Staged read-only cold NVRAM validation followed by native halt; no NVRAM write in this installer')
