from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS/arm64');img=r/'images/bigsur-launchd-jobs-02.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-launchd-jobs-01.hfs',img);tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus');d=r/'build/bigsur-launchd-probe'
for link,target in [('/etc','private/etc'),('/var','private/var')]:subprocess.run([tool,str(img),'symlink',link,target],check=True)
for p,path,mode in [(d/'usr/libexec/taskgated','/usr/libexec/taskgated','755'),(d/'System/Library/LaunchDaemons/com.apple.taskgated.plist','/System/Library/LaunchDaemons/com.apple.taskgated.plist','644')]+[(d/('org.ravyn.arm64-'+n+'.plist'),'/System/Library/LaunchDaemons/org.ravyn.arm64-'+n+'.plist','644') for n in ['probe','verify']]:
 subprocess.run([tool,str(img),'add',str(p),path],check=True);subprocess.run([tool,str(img),'chmod',mode,path],check=True)