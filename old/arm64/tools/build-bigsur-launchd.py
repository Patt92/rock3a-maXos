from pathlib import Path
import shutil,subprocess,hashlib,json
r=Path('/mnt/build/ravynOS/arm64');img=r/'images/bigsur-launchd-01.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-shell-01.hfs',img);tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
subprocess.run([tool,str(img),'rm','/sbin/launchd'],check=True)
for d in ['/private','/private/etc','/private/var','/private/var/run','/private/var/db','/private/tmp','/tmp','/System/Library/xpc','/System/Library/LaunchDaemons','/usr/libexec']:subprocess.run([tool,str(img),'mkdir',d],check=True)
rows=[]
for src,dst in [(r/'build/bigsur-base/sbin/launchd','/sbin/launchd')]+[(r/'build/bigsur-launchd-config/System/Library/xpc'/n,'/System/Library/xpc/'+n) for n in ['launchd.plist','launchd.plist.sig']]+[(r/'build/bigsur-launchd-config/System/Library/Templates/Data/private/etc'/n,'/private/etc/'+n) for n in ['passwd','group']]:
 subprocess.run([tool,str(img),'add',str(src),dst],check=True);subprocess.run([tool,str(img),'chmod','755' if dst=='/sbin/launchd' else '644',dst],check=True);rows.append({'path':dst,'sha256':hashlib.sha256(src.read_bytes()).hexdigest()})
(r/'logs/bigsur-launchd-root-01.json').write_text(json.dumps(rows,indent=2))