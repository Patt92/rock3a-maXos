#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,shutil,struct
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
source=r/'build/monterey-iosurface-driver-20261023/IOSurface.kext'
thin=r/'build/monterey-iosurface-x86_64-20261023'
fat=(source/'Contents/MacOS/IOSurface').read_bytes()
assert struct.unpack_from('>I',fat)[0]==0xcafebabe
slices=[struct.unpack_from('>5I',fat,8+i*20) for i in range(struct.unpack_from('>I',fat,4)[0])]
match=[x for x in slices if x[0]==0x1000007]
assert len(match)==1
_,_,offset,size,_=match[0]
assert thin.read_bytes()==fat[offset:offset+size]
dest=r/'build/monterey-iosurface-inputs-20261023/IOSurface.kext'
assert not dest.exists()
shutil.copytree(source,dest)
(dest/'Contents/MacOS/IOSurface').write_bytes(thin.read_bytes())
report={'source_bundle':str(source),'source_fat_sha256':hashlib.sha256(fat).hexdigest(),'x86_64_offset':offset,'x86_64_bytes':size,'thin_sha256':hashlib.sha256(thin.read_bytes()).hexdigest(),'byte_identical_slice':True,'bundle':str(dest)}
text=json.dumps(report,indent=2)+'\n'
for base in (r,w):
    (base/'logs/monterey-iosurface-inputs-20261023.json').write_text(text)
    for suffix in ('.log','-command.txt'):
        src=base/'logs'/('kernelcache-monterey-iosurface-native-20261023'+suffix)
        if src.exists(): shutil.copy2(src,src.with_name('monterey-iosurface-fat-input-attempt1-20261023'+suffix))
    src=base/'logs/monterey-iosurface-native-prelink-20261023.json'
    if src.exists(): shutil.copy2(src,base/'logs/monterey-iosurface-fat-input-attempt1-20261023.json')
print(text)
