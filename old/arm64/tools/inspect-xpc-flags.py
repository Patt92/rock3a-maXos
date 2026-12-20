from pathlib import Path
import mmap,struct
r=Path('/mnt/build/ravynOS/arm64');p=r/'build/bigsur-base/System/Library/dyld/dyld_shared_cache_arm64e'
with p.open('rb') as f:
 m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);mo,mc=struct.unpack_from('<II',m,16);maps=[struct.unpack_from('<QQQII',m,mo+i*32) for i in range(mc)]
 def read(va,n):
  v=next(t for t in maps if t[0]<=va<t[0]+t[1]);return m[va-v[0]+v[2]:va-v[0]+v[2]+n]
 for va in [0x180049181,0x18004918f,0x1800491a4,0x1800491bd,0x1800491c4,0x1800491f6,0x1a2f1c000+0xbd0,0x1a2f1c000+0x428,0x1a2f1c000+0x1058]:
  print(hex(va),repr(read(va,90).split(b'\0')[0]) if va<0x190000000 else hex(struct.unpack('<Q',read(va,8))[0]))