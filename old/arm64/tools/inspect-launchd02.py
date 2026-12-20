from pathlib import Path
import shutil,subprocess,struct,mmap,json
r=Path('/mnt/build/ravynOS'); a=r/'arm64'; p=a/'images/arm-bigsur-launchd-02'
shutil.copy2(a/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837.unstripped',p/'kernel.arm64.unstripped')
shutil.copy2(a/'images/arm-bigsur-shell-01/kernel.arm64.unstripped',a/'images/arm-bigsur-interactive-02/kernel.arm64.unstripped')
pc=(0x80001db0c85cc & ((1<<47)-1))-0x5ae14000
cache=a/'build/bigsur-base/System/Library/dyld/dyld_shared_cache_arm64e'
with cache.open('rb') as f:
 m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);mo,mc=struct.unpack_from('<II',m,16)
 for i in range(mc):
  va,sz,off,_,_=struct.unpack_from('<QQQII',m,mo+i*32)
  if va<=pc<va+sz:
   out=a/'build/launchd02-thread-entry.bin';out.write_bytes(m[pc-va+off-64:pc-va+off+160]);break
cur=''
for l in Path(str(cache)+'.map').read_text().splitlines():
 if l.startswith('/'):cur=l
 if '__TEXT' in l:
  import re
  t=re.findall(r'0x([0-9a-fA-F]+)',l)
  if len(t)>=2 and int(t[0],16)<=pc<int(t[1],16):print(cur,l,hex(pc))
print(subprocess.check_output(['aarch64-linux-gnu-objdump','-D','-b','binary','-m','aarch64','--adjust-vma='+hex(pc-64),str(out)],text=True))