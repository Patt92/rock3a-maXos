from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS/arm64');p=r/'tools/build-bigsur-journal-root.py';s=p.read_text().replace("# The host HFS library's bulk copier restores mode bits from the extracted tree.","# Bulk copying does not preserve executable bits. Restore the input-root modes.")
n="rows=[]\nfor p in tree.rglob('*'):";s=s.replace(n,"""for p in tree.rglob('*'):
 if p.is_file():
  path='/'+p.relative_to(tree).as_posix()
  mode='755' if path=='/usr/lib/dyld' or path.startswith(('/sbin/','/bin/','/usr/libexec/','/System/Library/Filesystems/')) else '644'
  subprocess.run([tool,str(img),'chmod',mode,path],check=True,stdout=subprocess.DEVNULL)
rows=[]
for p in tree.rglob('*'):""");p.write_text(s)
img=r/'images/bigsur-launchd-journal-03.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-launchd-journal-02.hfs',img);tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
for p in (r/'build/bigsur-journal-root/System/Library/Filesystems').rglob('*'):
 if p.is_file():subprocess.run([tool,str(img),'chmod','755','/'+p.relative_to(r/'build/bigsur-journal-root').as_posix()],check=True,stdout=subprocess.DEVNULL)