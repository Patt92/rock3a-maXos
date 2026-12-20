from pathlib import Path
import subprocess,hashlib,json
r=Path('/mnt/build/ravynOS/arm64');tree=r/'build/bigsur-journal-root';tree.mkdir(exist_ok=False);tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
subprocess.run([tool,str(r/'images/bigsur-launchd-02.hfs'),'extractall','/',str(tree)],check=True,stdout=subprocess.DEVNULL)
img=r/'images/bigsur-launchd-journal-01.hfs';assert not img.exists()
with img.open('xb') as f:f.truncate(768*1024*1024)
subprocess.run([str(r/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-J','-v','RavynAppleBoot',str(img)],check=True)
subprocess.run([tool,str(img),'addall',str(tree),'/'],check=True,stdout=subprocess.DEVNULL)
# Bulk copying does not preserve executable bits. Restore the input-root modes.
for p in tree.rglob('*'):
 if p.is_file():
  path='/'+p.relative_to(tree).as_posix()
  mode='755' if path=='/usr/lib/dyld' or path.startswith(('/sbin/','/bin/','/usr/libexec/','/System/Library/Filesystems/')) else '644'
  subprocess.run([tool,str(img),'chmod',mode,path],check=True,stdout=subprocess.DEVNULL)
rows=[]
for p in tree.rglob('*'):
 if p.is_file():rows.append({'path':'/'+p.relative_to(tree).as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
(r/'logs/bigsur-launchd-journal-root-01.json').write_text(json.dumps({'files':rows,'image_sha256':hashlib.sha256(img.read_bytes()).hexdigest(),'journaled':True},indent=2))