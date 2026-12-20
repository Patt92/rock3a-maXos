#!/usr/bin/env python3
"""Build a taskgated RunAtLoad experiment from the original Apple launchd payload."""
from pathlib import Path
import plistlib, subprocess, shutil, hashlib, json
r=Path('/mnt/build/ravynOS/arm64')
base=r/'images/bigsur-launchd-interactive-01.hfs'
img=r/'images/bigsur-launchd-taskgated-runatload-01.hfs'
assert base.is_file() and not img.exists()
shutil.copyfile(base,img)
tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
def hfs(*args):
    return subprocess.run([tool,str(img),*args],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True).stdout
build=r/'build/bigsur-launchd-taskgated'; build.mkdir(exist_ok=False)
extract=r/'downloads/bigsur-11.6-20G165/BaseSystem.dmg'
subprocess.run(['7z','x','-y','-o'+str(build),str(extract),'bin/ps'],check=True,stdout=subprocess.DEVNULL)
ps=build/'bin/ps'
plist_path='/System/Library/LaunchDaemons/com.apple.taskgated.plist'
pl=build/'taskgated-original.plist'
hfs('extract',plist_path,str(pl))
obj=plistlib.loads(pl.read_bytes())
assert obj['Label']=='com.apple.taskgated' and obj['MachServices']['com.apple.taskgated']['TaskSpecialPort']==9
obj['RunAtLoad']=True
patched=plistlib.dumps(obj,fmt=plistlib.FMT_XML,sort_keys=True)
newpl=build/'taskgated-runatload.plist'; newpl.write_bytes(patched)
hfs('rm',plist_path); hfs('add',str(newpl),plist_path); hfs('chmod','644',plist_path)
hfs('add',str(ps),'/bin/ps'); hfs('chmod','755','/bin/ps')
for path,data in [('/System/Library/LaunchDaemons/com.apple.taskgated.plist',patched),('/bin/ps',ps.read_bytes())]:
    rb=build/(path.rsplit('/',1)[-1]+'.readback')
    hfs('extract',path,str(rb))
    assert rb.read_bytes()==data
meta={
 'base_image':str(base),'base_sha256':hashlib.sha256(base.read_bytes()).hexdigest(),
 'image':str(img),'image_sha256':hashlib.sha256(img.read_bytes()).hexdigest(),
 'taskgated_binary_original':True,'taskgated_plist_original':str(plist_path),
 'taskgated_plist_changed_only':['RunAtLoad=true'],
 'taskgated_plist_sha256':hashlib.sha256(patched).hexdigest(),
 'ps_source':'Apple Big Sur 11.6 /20G165 BaseSystem /bin/ps',
 'ps_sha256':hashlib.sha256(ps.read_bytes()).hexdigest(),
 'readback_matches':True
}
(r/'logs/bigsur-launchd-taskgated-runatload-root-01.json').write_text(json.dumps(meta,indent=2)+'\n')
print(json.dumps(meta,indent=2))
