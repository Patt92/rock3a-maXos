from pathlib import Path
import base64,bisect,json,re,struct,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
raw=(w/'logs/monterey-iosurface302-portlock-20261023-m-serial.raw').read_text(errors='replace').replace('\r','')
encoded=raw.split('\nLOGINWINDOW_KC_BEGIN\n')[-1].split('\nLOGINWINDOW_KC_END')[0]
data=base64.b64decode(''.join(encoded.split()),validate=True)
(r/'logs/loginwindow-m-kernel.kcdata').write_bytes(data)
nm=subprocess.check_output(['llvm-nm','-n',str(r/'build/kernel-monterey-iosurface302-kpis-portlock-20261023-unstripped')],text=True)
symbols=[]
for line in nm.splitlines():
 parts=line.split()
 if len(parts)==3:
  try:symbols.append((int(parts[0],16),parts[2]))
  except ValueError:pass
symbols.sort();addrs=[v[0] for v in symbols]
off=0;kernel=[];records=[]
while off<len(data):
 typ,size,flags=struct.unpack_from('<IIQ',data,off);body=data[off+16:off+16+size]
 if typ==0x11 or 0x20<=typ<=0x2f:
  subtype=flags>>32;count=flags&0xffffffff
  records.append({'type':hex(subtype),'count':count,'bytes':size})
  if subtype==0x914:
   for i in range(count):
    address=struct.unpack_from('<Q',body,i*8)[0];n=bisect.bisect_right(addrs,address)-1
    kernel.append({'address':hex(address),'symbol':symbols[n][1] if n>=0 else '?',
                   'offset':hex(address-symbols[n][0]) if n>=0 else '?'})
 off+=16+size
report={'kcdata_bytes':len(data),'arrays':records,'kernel':kernel}
for base in (r,w):(base/'logs/loginwindow-m-kernel-stack-20261023.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
