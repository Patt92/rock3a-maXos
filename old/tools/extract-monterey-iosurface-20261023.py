#!/usr/bin/env python3
"""Extract the genuine Monterey IOSurface bundle from the immutable G root."""
from pathlib import Path
import hashlib,json,plistlib,subprocess,time
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
disk=w/'vmware/monterey-actual-root-cachepath/monterey-root-monterey-loginwindow-user501-20261022-g.vmdk'
dev='/dev/nbd14';out=r/'build/monterey-iosurface-driver-20261023'
prefix='MontereyLab/System/Library/Extensions/IOSurface.kext/'
assert not Path('/sys/block/nbd14/pid').exists()
out.mkdir(exist_ok=False)
before=(disk.stat().st_size,disk.stat().st_mtime_ns)
def run(*args,binary=False):
    p=subprocess.run(list(map(str,args)),check=True,capture_output=True,text=not binary)
    return p.stdout
run('qemu-nbd','--read-only','--connect='+dev,disk)
try:
    for _ in range(100):
        if Path(dev+'p1').exists(): break
        time.sleep(.1)
    assert Path('/sys/block/nbd14/ro').read_text().strip()=='1'
    listing=run('7z','l','-slt','-r',dev+'p1','*IOSurface*')
    (out/'listing.txt').write_text(listing)
    files=[]
    for block in listing.split('\n\n'):
        d=dict(x.split(' = ',1) for x in block.splitlines() if ' = ' in x)
        path=d.get('Path','')
        if not path.startswith(prefix) or d.get('Folder')=='+' or 'Size' not in d: continue
        dest=out/'IOSurface.kext'/path[len(prefix):]
        assert '..' not in dest.parts and int(d['Size'])<20*1024*1024
        data=run('7z','x','-so',dev+'p1',path,binary=True)
        assert len(data)==int(d['Size'])
        dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        files.append({'archive_path':path,'output':str(dest),'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
    assert (disk.stat().st_size,disk.stat().st_mtime_ns)==before
    info=out/'IOSurface.kext/Contents/Info.plist'
    pl=plistlib.loads(info.read_bytes()) if info.exists() else {}
    exe=out/'IOSurface.kext/Contents/MacOS/IOSurface'
    report={'source_root':str(disk),'read_only':True,'files':files,'version':pl.get('CFBundleVersion'),'dependencies':pl.get('OSBundleLibraries'),'executable_present':exe.exists()}
    text=json.dumps(report,indent=2)+'\n'
    for base in (r,w): (base/'logs/monterey-iosurface-extraction-20261023.json').write_text(text)
    print(text)
finally: run('qemu-nbd','--disconnect',dev)
