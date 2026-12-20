from pathlib import Path
import shutil,subprocess,plistlib,json,hashlib
r=Path('/mnt/build/ravynOS/arm64');d=r/'build/bigsur-launchd-probe';d.mkdir(exist_ok=False)
subprocess.run(['7z','x','-y','-o'+str(d),str(r/'downloads/bigsur-11.6-20G165/BaseSystem.dmg'),'bin/launchctl','bin/sleep'],check=True,stdout=subprocess.DEVNULL)
img=r/'images/bigsur-launchd-jobs-01.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-launchd-journal-04.hfs',img);tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
for path in ['/Library','/Library/LaunchDaemons']:subprocess.run([tool,str(img),'mkdir',path],check=True,stdout=subprocess.DEVNULL)
rows=[]
def add(p,path,mode):
 subprocess.run([tool,str(img),'add',str(p),path],check=True,stdout=subprocess.DEVNULL);subprocess.run([tool,str(img),'chmod',mode,path],check=True,stdout=subprocess.DEVNULL);rows.append({'path':path,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
for n in ['launchctl','sleep']:add(d/'bin'/n,'/bin/'+n,'755')
for name,script in [('probe','printf "RAVYN-LAUNCHD-JOB pid=%s ppid=%s value=%s\\n" "$$" "$PPID" "$((11*11))"; /bin/echo RAVYN-LAUNCHD-EXTERNAL-OK; /bin/ls /bin; exit 7'),('verify','/bin/sleep 2; /bin/launchctl print system/org.ravyn.arm64-probe; printf "RAVYN-LAUNCHD-VERIFY-COMPLETE\\n"')]:
 path=d/('org.ravyn.arm64-'+name+'.plist');obj={'Label':'org.ravyn.arm64-'+name,'ProgramArguments':['/bin/bash','-c',script],'RunAtLoad':True,'StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'};path.write_bytes(plistlib.dumps(obj));add(path,'/Library/LaunchDaemons/'+path.name,'644')
(r/'logs/bigsur-launchd-jobs-root-01.json').write_text(json.dumps(rows,indent=2))