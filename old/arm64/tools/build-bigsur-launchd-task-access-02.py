#!/usr/bin/env python3
from pathlib import Path
import shutil,subprocess,hashlib,json
r=Path('/mnt/build/ravynOS/arm64'); base=r/'images/bigsur-launchd-taskgated-runatload-01.hfs'
img=r/'images/bigsur-launchd-task-access-02.hfs'; assert base.is_file() and not img.exists()
shutil.copyfile(base,img); tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
sample=r/'build/bigsur-launchd-task-access/usr/bin/sample'; assert sample.is_file()
def hfs(*args): return subprocess.run([tool,str(img),*args],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True).stdout
hfs('mkdir','/usr/bin')
hfs('add',str(sample),'/usr/bin/sample'); hfs('chmod','755','/usr/bin/sample')
rb=r/'build/bigsur-launchd-task-access/sample-02.readback'; hfs('extract','/usr/bin/sample',str(rb))
assert rb.read_bytes()==sample.read_bytes()
meta={'base_image':str(base),'base_sha256':hashlib.sha256(base.read_bytes()).hexdigest(),'image':str(img),
'image_sha256':hashlib.sha256(img.read_bytes()).hexdigest(),'sample_path':'/usr/bin/sample',
'sample_sha256':hashlib.sha256(sample.read_bytes()).hexdigest(),'readback_matches':True,
'taskgated_plist_variant':'original Apple plist plus RunAtLoad=true'}
(r/'logs/bigsur-launchd-task-access-root-02.json').write_text(json.dumps(meta,indent=2)+'\n')
print(json.dumps(meta,indent=2))
