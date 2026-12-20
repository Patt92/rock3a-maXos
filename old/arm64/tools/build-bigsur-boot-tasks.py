from pathlib import Path
import subprocess,shutil,hashlib,json
r=Path('/mnt/build/ravynOS/arm64');dst=r/'build/bigsur-boot-tasks';dst.mkdir(exist_ok=True)
subprocess.run(['7z','x','-y','-o'+str(dst),str(r/'downloads/bigsur-11.6-20G165/BaseSystem.dmg'),'sbin/fsck','sbin/mount','System/Library/Filesystems/hfs.fs/*','usr/libexec/dirhelper'],check=True,stdout=subprocess.DEVNULL)
img=r/'images/bigsur-launchd-02.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-launchd-01.hfs',img);tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus');rows=[]
for p in sorted(dst.rglob('*')):
 rel='/'+p.relative_to(dst).as_posix()
 if p.is_dir():
  parts=Path(rel).parts
  for i in range(2,len(parts)+1):subprocess.run([tool,str(img),'mkdir',str(Path(*parts[:i]))],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 elif p.is_file():
  subprocess.run([tool,str(img),'add',str(p),rel],check=True,stdout=subprocess.DEVNULL);subprocess.run([tool,str(img),'chmod','755',rel],check=True,stdout=subprocess.DEVNULL);rows.append({'path':rel,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
# fsck helpers in Apple's source image are symlinks; supply the identical genuine target bytes.
p=dst/'System/Library/Filesystems/hfs.fs/Contents/Resources/fsck_hfs'
if p.exists():
 subprocess.run([tool,str(img),'add',str(p),'/sbin/fsck_hfs'],check=True);subprocess.run([tool,str(img),'chmod','755','/sbin/fsck_hfs'],check=True)
(r/'logs/bigsur-launchd-root-02.json').write_text(json.dumps(rows,indent=2))
shutil.copy2(r/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837.unstripped',r/'images/arm-bigsur-launchd-03/kernel.arm64.unstripped')