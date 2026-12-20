import struct,pathlib,subprocess,json,hashlib,re
p=pathlib.Path('/mnt/build/ravynOS/build/monterey-sandbox-analysis/Sandbox-monterey'); b=p.read_bytes()
ncmd=struct.unpack_from('<I',b,16)[0]; off=32; secs=[]
for _ in range(ncmd):
 cmd,size=struct.unpack_from('<II',b,off)
 if cmd==0x19:
  n=struct.unpack_from('<I',b,off+64)[0]
  for i in range(n):
   o=off+72+80*i; sn,sg,va,sz,fo=struct.unpack_from('<16s16sQQI',b,o)
   secs.append(dict(name=sn.rstrip(b'\0').decode(),segment=sg.rstrip(b'\0').decode(),va=va,size=sz,offset=fo))
 off+=size
def raw(va,n):
 for s in secs:
  if s['va']<=va< s['va']+s['size']: return b[s['offset']+va-s['va']:s['offset']+va-s['va']+n]
 raise ValueError(hex(va))
def string(va):
 if not va:return None
 try:return raw(va,1000).split(b'\0')[0].decode()
 except:return 'UNMAPPED:'+hex(va)
txt=pathlib.Path('/mnt/build/ravynOS/logs/monterey-allocator-donor-objdump.txt').read_text()
syms={}
for line in txt.splitlines():
 m=re.match(r'([0-9a-f]{16})\s+.*\s(__?[^ ]+)$',line)
 if m:syms[int(m[1],16)]=m[2]
fixed=[];var=[]
for s in secs:
 if s['name']=='__kalloc_type':
  for a in range(s['va'],s['va']+s['size'],64):
   r=raw(a,64);zone,stats,name,nxt,sig,flags,size,u1,u2=struct.unpack('<QQQQQIIQQ',r)
   fixed.append(dict(address=hex(a),symbol=syms.get(a),raw_hex=r.hex(),zone=zone,stats=stats,name=string(name),next=nxt,signature=string(sig),flags=hex(flags),size=size,unused1=u1,unused2=u2))
 if s['name']=='__kalloc_var':
  for a in range(s['va'],s['va']+s['size'],80):
   r=raw(a,80);version,hdr,elem,stats,name,nxt,heap=struct.unpack_from('<HHIQQQH',r)
   sh,st,flags=struct.unpack_from('<QQI',r,56)
   var.append(dict(address=hex(a),symbol=syms.get(a),raw_hex=r.hex(),version=version,header_size=hdr,element_size=elem,stats=stats,name=string(name),next=nxt,heap_start=heap,zones=r[34:54].hex(),header_signature=string(sh),type_signature=string(st),flags=hex(flags)))
calls=[];lines=txt.splitlines()
for i,l in enumerate(lines):
 if re.search(r'\b(callq|jmp)\s+_(IOMallocTypeImpl|IOFreeTypeImpl|IOMallocTypeVarImpl|IOFreeTypeVarImpl|IOMallocData|IOFreeData|zone_create_ro)\b',l):
  calls.append(dict(instruction=l.strip(),context=lines[max(0,i-12):i+4]))
out=dict(artifact=str(p),sha256=hashlib.sha256(b).hexdigest(),sections=secs,fixed_descriptors=fixed,variable_descriptors=var,calls=calls,notes=['Raw descriptor parsing; reference offsets independently checked against sizes. No execution observed.','All descriptor pointers remain unslid on-disk virtual addresses.'])
pathlib.Path('/mnt/build/ravynOS/logs/monterey-allocator-donor-audit-raw.json').write_text(json.dumps(out,indent=2))
print('fixed',len(fixed),'variable',len(var),'calls',len(calls))
print(json.dumps(fixed[:3]+var[:3],indent=2))
for c in calls:
 if '_zone_create_ro' in c['instruction']:print('\n'.join(c['context']))
