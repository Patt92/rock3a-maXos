from pathlib import Path
import mmap,struct,subprocess
r=Path('/mnt/build/ravynOS/arm64');p=r/'build/bigsur-base/System/Library/dyld/dyld_shared_cache_arm64e'
with p.open('rb') as f:
 m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);mo,mc=struct.unpack_from('<II',m,16);maps=[struct.unpack_from('<QQQII',m,mo+i*32) for i in range(mc)];va=0x180016000;sz=0x38000;v=next(t for t in maps if t[0]<=va<t[0]+t[1]);b=m[va-v[0]+v[2]:va-v[0]+v[2]+sz];out=r/'build/libxpc-text.bin';out.write_bytes(b)
 text=subprocess.check_output(['aarch64-linux-gnu-objdump','-D','-b','binary','-m','aarch64','--adjust-vma='+hex(va),str(out)],text=True);(r/'logs/libxpc-text-disassembly.txt').write_text(text);lines=text.splitlines()
 for i,l in enumerate(lines):
  if '#0x8d' in l:print('\n'.join(lines[max(0,i-12):i+9]))