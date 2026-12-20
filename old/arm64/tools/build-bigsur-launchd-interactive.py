#!/usr/bin/env python3
"""Build an isolated Apple Big Sur launchd interactive-console acceptance root."""
from pathlib import Path
import plistlib, shutil, subprocess, hashlib, json
r=Path('/mnt/build/ravynOS/arm64')
base=r/'images/bigsur-launchd-xpcproxy-01.hfs'
img=r/'images/bigsur-launchd-interactive-01.hfs'
assert base.is_file() and not img.exists()
shutil.copyfile(base,img)
tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
def hfs(*args):
    return subprocess.run([tool,str(img),*args],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True).stdout
for path in [
    '/private/etc/rc.server',
    '/System/Library/LaunchDaemons/org.ravyn.arm64-probe.plist',
    '/System/Library/LaunchDaemons/org.ravyn.arm64-verify.plist',
    '/Library/LaunchDaemons/org.ravyn.arm64-probe.plist',
    '/Library/LaunchDaemons/org.ravyn.arm64-verify.plist',
]:
    hfs('rm',path)
build=r/'build/bigsur-launchd-interactive'; build.mkdir(exist_ok=False)
rows=[]
def add_bytes(name,path,data,mode='644'):
    host=build/name
    host.write_bytes(data)
    hfs('add',str(host),path)
    hfs('chmod',mode,path)
    readback=build/(name+'.readback')
    hfs('extract',path,str(readback))
    assert readback.read_bytes()==data
    rows.append({'path':path,'mode':mode,'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),'readback_matches':True})
probe={
 'Label':'org.ravyn.arm64-probe',
 'ProgramArguments':['/bin/bash','-c','printf "RAVYN-LAUNCHD-JOB pid=%s ppid=%s value=%s\\n" "$$" "$PPID" "$((11*11))"; /bin/echo RAVYN-LAUNCHD-EXTERNAL-OK; /bin/ls /bin; exit 7'],
 'RunAtLoad':True,'StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'
}
interactive={
 'Label':'org.ravyn.arm64-interactive',
 'ProgramArguments':['/bin/bash','-i'],
 'EnvironmentVariables':{'PS1':'RAVYN-PROMPT> ','TERM':'dumb','PATH':'/bin:/sbin:/usr/bin:/usr/sbin'},
 'RunAtLoad':True,'StandardInPath':'/dev/console','StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'
}
for name,obj in [('probe',probe),('interactive',interactive)]:
    data=plistlib.dumps(obj,fmt=plistlib.FMT_XML,sort_keys=True)
    add_bytes(name+'.plist','/Library/LaunchDaemons/org.ravyn.arm64-'+name+'.plist',data)
(r/'logs/bigsur-launchd-interactive-root-01.json').write_text(json.dumps({
 'base_image':str(base),'base_sha256':hashlib.sha256(base.read_bytes()).hexdigest(),
 'image':str(img),'image_sha256':hashlib.sha256(img.read_bytes()).hexdigest(),
 'removed_paths':['/private/etc/rc.server','duplicate probe and verify plists in both daemon directories'],
 'files':rows,'launchd_jobs':[probe,interactive]
},indent=2)+'\n')
print('Built',img,'SHA256',hashlib.sha256(img.read_bytes()).hexdigest())
print(json.dumps(rows,indent=2))
