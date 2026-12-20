#!/usr/bin/env python3
"""Add the genuine Darwin-19 IOSurface driver to the existing Monterey cache."""
from pathlib import Path
import hashlib,json,os,struct,subprocess
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
source=r/'logs/kernelcache-monterey-windowserver-framebuffer-filter-trace-20261022-command.txt'
args=source.read_text().splitlines()
old=r/'images/kernelcache-monterey-windowserver-framebuffer-filter-trace-20261022'
cache=r/'images/kernelcache-monterey-iosurface-native-20261023'
driver=r/'build/monterey-iosurface-inputs-20261023/IOSurface.kext'
binary=driver/'Contents/MacOS/IOSurface'
kernel=r/'build/kernel-monterey-windowserver-framebuffer-filter-trace-20261022'
graphics=r/'build/obj/IOGraphics/IOGOPFramebuffer.kext/Contents/MacOS/IOGOPFramebuffer'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(binary)=='fab72eeac8aa8ba0e205b8639b9f18e7cf905c1fea650fd8b0e4794c786b6481'
assert sha(kernel)=='537a71704ee372169102fc7191c799aa3d16dd7386edbb3d2448699ed76b1563'
assert sha(graphics)=='83a707c4533c9b31c1c58a5ee503f44afcf65811ba3c431f4cda5a73b6bf7bf4'
assert not any('IOSurface.kext' in x for x in args)
assert args.count(str(old))==1 and not cache.exists()
args[args.index(str(old))]=str(cache)
args.append(str(driver))
command=r/'logs/kernelcache-monterey-iosurface-native-20261023-command.txt'
command.write_text('\n'.join(args)+'\n')
env=os.environ.copy()
env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
log=r/'logs/kernelcache-monterey-iosurface-native-20261023.log'
with log.open('w') as f:
    p=subprocess.run(args,cwd=r,env=env,stdout=f,stderr=subprocess.STDOUT)
report={'prelink_exit':p.returncode,'driver_version':'302.15','driver_source':'Genuine Monterey 12.7.6 payload IOSurface, extracted read-only from preserved G root',
        'driver_sha256':sha(binary),'driver_plist_sha256':sha(driver/'Contents/Info.plist'),
        'kernel_sha256':sha(kernel),'graphics_sha256':sha(graphics),'command_file':str(command),'log':str(log),
        'native_runtime':'UNTESTED'}
if cache.exists():
    data=cache.read_bytes()
    report.update(cache_bytes=len(data),cache_sha256=sha(cache))
    if p.returncode==0:
        assert data[:8]==b'compnull' and data[384:388]==bytes.fromhex('cffaedfe')
        assert len(data)==384+struct.unpack_from('>I',data,12)[0]
        assert 'Finished!' in log.read_text()
        fat=cache.with_name(cache.name+'-fat')
        assert not fat.exists()
        fat.write_bytes(struct.pack('>7I',0xcafebabe,1,0x1000007,3,28,len(data),0)+data)
        report.update(fat=str(fat),fat_bytes=fat.stat().st_size,fat_sha256=sha(fat))
text=json.dumps(report,indent=2)+'\n'
for base in (r,w): (base/'logs/monterey-iosurface-native-prelink-20261023.json').write_text(text)
print(text)
if p.returncode: print('\n'.join(log.read_text().splitlines()[-45:]))
raise SystemExit(p.returncode)
