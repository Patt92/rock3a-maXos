from pathlib import Path
import argparse,json,re,struct,mmap,subprocess
r=Path('/mnt/build/ravynOS/arm64');p=argparse.ArgumentParser();p.add_argument('--probe',required=True);args=p.parse_args();raw=(r/'logs'/(args.probe+'-miniuart.raw')).read_text();fault=re.search(r'USER ABORT:.*pc=0x([0-9a-f]+)',raw);slide=re.search(r'RAVYN-DYLD-CACHE.*slide=0x([0-9a-f]+)',raw);pc=int(fault[1],16)-int(slide[1],16)
cache=r/'build/bigsur-base/System/Library/dyld/dyld_shared_cache_arm64e'
with cache.open('rb') as f:
 m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);mo,mc=struct.unpack_from('<II',m,16);maps=[struct.unpack_from('<QQQII',m,mo+i*32) for i in range(mc)]
 mapping=next(t for t in maps if t[0]<=pc<t[0]+t[1]);start=pc-64;offset=start-mapping[0]+mapping[2];data=m[offset:offset+192]
 image=None
 for line in (Path(str(cache)+'.map')).read_text().splitlines():
  if line.startswith('/'):current=line
  match=re.search(r'__TEXT 0x([0-9A-Fa-f]+) -> 0x([0-9A-Fa-f]+)',line)
  if match and int(match[1],16)<=pc<int(match[2],16):image=current;break
 out=r/'build'/(args.probe+'-fault');out.mkdir(exist_ok=True);(out/'bytes.bin').write_bytes(data);(out/'code.S').write_text('.text\n.globl _start\n_start:\n.incbin "'+str(out/'bytes.bin')+'"\n')
 subprocess.run(['clang','-target','aarch64-none-elf','-march=armv8.3-a','-c',str(out/'code.S'),'-o',str(out/'code.o')],check=True)
 result=subprocess.check_output(['llvm-objdump','-D','--mattr=+pauth','--adjust-vma='+hex(start),str(out/'code.o')],text=True)
 report={'probe':args.probe,'unslid_pc':hex(pc),'image':image,'cache_file_offset':offset+64,'disassembly':result};(r/'logs'/(args.probe+'-fault.json')).write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))