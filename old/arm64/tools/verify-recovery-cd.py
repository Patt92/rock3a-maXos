#!/usr/bin/env python3
"""Verify one original 20G165 Recovery CodeDirectory and its pinned cache entry."""
from pathlib import Path
import argparse,hashlib,json,struct
r=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser()
p.add_argument('relative_binary');p.add_argument('output',type=Path)
a=p.parse_args()
base=r/'arm64/build/recovery-base-full-01/files'
source=(base/a.relative_binary).resolve()
assert source.is_relative_to(base) and source.is_file()
out=a.output.resolve();assert out.is_relative_to(r/'arm64')
b=source.read_bytes()
assert len(b)>=32 and struct.unpack_from('<I',b)[0]==0xfeedfacf
off=32;sigoff=sigsize=None
for _ in range(struct.unpack_from('<I',b,16)[0]):
 cmd,size=struct.unpack_from('<II',b,off)
 assert size>=8 and off+size<=len(b)
 if cmd==0x1d:sigoff,sigsize=struct.unpack_from('<II',b,off+8)
 off+=size
assert sigoff is not None and sigoff+sigsize<=len(b)
sig=b[sigoff:sigoff+sigsize]
magic,length,count=struct.unpack_from('>III',sig)
assert magic==0xfade0cc0 and length<=len(sig)
slots={}
for i in range(count):
 slot,start=struct.unpack_from('>II',sig,12+8*i)
 assert start+8<=length
 m,n=struct.unpack_from('>II',sig,start)
 assert n>=8 and start+n<=length
 slots[slot]=sig[start:start+n]
# Some original Apple executables carry a SHA1 primary CodeDirectory plus
# an alternate SHA256 directory. Verify the actual SHA256 directory selected
# by this Recovery trust cache, without accepting SHA1-only signatures.
sha256_directories=[(slot,data) for slot,data in slots.items()
 if (slot==0 or 0x1000<=slot<=0x1005) and len(data)>=40
 and struct.unpack_from('>I',data)[0]==0xfade0c02 and data[36:38]==bytes([32,2])]
assert len(sha256_directories)==1
cdslot,cd=sha256_directories[0]
magic,_,version,flags,hashoff,identoff,nspecial,ncode,limit=struct.unpack_from('>9I',cd)
hsize,htype,platform,pages=struct.unpack_from('4B',cd,36)
assert magic==0xfade0c02 and htype==2 and hsize==32
assert limit<=sigoff and 0<pages<32 and ncode==(limit+(1<<pages)-1)//(1<<pages)
assert hashoff+ncode*hsize<=len(cd) and hashoff>=nspecial*hsize
for i in range(ncode):
 assert hashlib.sha256(b[i*(1<<pages):min((i+1)*(1<<pages),limit)]).digest()==cd[hashoff+i*hsize:hashoff+(i+1)*hsize],i
verified=[]
for slot,data in slots.items():
 if 0<slot<=nspecial:
  assert hashlib.sha256(data).digest()==cd[hashoff-slot*hsize:hashoff-(slot-1)*hsize],slot
  verified.append(slot)
tc=(r/'arm64/build/bigsur-kc-20g165/022-12376-025.dmg.trustcache').read_bytes()
expected='4cd1ad16d925742b0a1a3181fbc92f6de6dd6c9e5b4a3b4b172a711fa59c7a3ab8652eae596387867d92a380ef88bc02'
assert hashlib.sha384(tc).hexdigest()==expected
def find_cache(data):
 off=0
 while off<len(data):
  tag=data[off];off+=1;n=data[off];off+=1
  if n&128:
   k=n&127;assert k>0 and off+k<=len(data)
   n=int.from_bytes(data[off:off+k],'big');off+=k
  assert off+n<=len(data)
  value=data[off:off+n];off+=n
  if tag==4 and len(value)>24 and struct.unpack_from('<I',value)[0]==1 and len(value)==24+22*struct.unpack_from('<I',value,20)[0]:return value
  if tag&32:
   found=find_cache(value)
   if found:return found
cache=find_cache(tc);assert cache is not None
h=hashlib.sha256(cd).digest()
matches=[i for i in range(struct.unpack_from('<I',cache,20)[0]) if cache[24+22*i:44+22*i]==h[:20]]
assert len(matches)==1
index=matches[0];entry=cache[24+22*index:46+22*index]
assert entry[20]==2
result=dict(source=str(source),codedirectory_slot=hex(cdslot),file_sha256=hashlib.sha256(b).hexdigest(),codedirectory_sha256=h.hex(),code_pages_verified=ncode,code_page_bytes=1<<pages,present_special_slots_verified=verified,cache_sha384=expected,cache_manifest_digest_matches=True,cache_record=index,cache_entry_flags=entry[21],codedirectory_flags=hex(flags),identity=cd[identoff:cd.index(0,identoff)].decode(),verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
out.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
