from pathlib import Path
import struct,mmap
r=Path('/mnt/build/ravynOS/arm64');p=r/'build/bigsur-base/System/Library/dyld/dyld_shared_cache_arm64e'
with p.open('rb') as f:
 m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);mo,mc=struct.unpack_from('<II',m,16);maps=[struct.unpack_from('<QQQII',m,mo+i*32) for i in range(mc)]
 def off(va):
  v=next(t for t in maps if t[0]<=va<t[0]+t[1]);return va-v[0]+v[2]
 cur='';images={}
 for l in Path(str(p)+'.map').read_text().splitlines():
  if l.startswith('/'):cur=l
  if '__TEXT ' in l:
   import re
   images[cur]=int(re.search('0x([A-Fa-f0-9]+)',l)[1],16)
 for name in ['/usr/lib/system/libsystem_kernel.dylib','/usr/lib/system/libxpc.dylib']:
  base=off(images[name]);nc=struct.unpack_from('<I',m,base+16)[0];c=base+32
  for i in range(nc):
   cmd,sz=struct.unpack_from('<II',m,c)
   if cmd==2:
    symoff,nsyms,stroff,strsize=struct.unpack_from('<IIII',m,c+8);syms=[]
    for j in range(nsyms):
     idx,typ,sect,desc,va=struct.unpack_from('<IBBHQ',m,symoff+j*16)
     if idx and idx<strsize:
      end=m.find(b'\0',stroff+idx);nm=m[stroff+idx:end].decode(errors='replace');syms.append((va,nm))
    (r/'logs'/(Path(name).name+'-symbols.txt')).write_text('\n'.join(hex(v)+' '+nm for v,nm in syms))
    for va,nm in syms:
     if va==0x19b4e0c18 or 'bootstrap' in nm or 'initialize' in nm or 0x180016c00<=va<=0x180018000:print(name,hex(va),nm)
   c+=sz