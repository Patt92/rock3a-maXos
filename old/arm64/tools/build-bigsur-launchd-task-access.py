#!/usr/bin/env python3
from pathlib import Path
import shutil,subprocess,hashlib,json
r=Path('/mnt/build/ravynOS/arm64'); base=r/'images/bigsur-launchd-taskgated-runatload-01.hfs'
img=r/'images/bigsur-launchd-task-access-01.hfs'; assert base.is_file() and not img.exists()
shutil.copyfile(base,img); tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus')
sample=r/'build/bigsur-launchd-task-access/usr/bin/sample'
assert sample.is_file()
subprocess.run([tool,str(img),'add',str(sample),'/usr/bin/sample'],check=True,stdout=subprocess.DEVNULL)
subprocess.run([tool,str(img),'chmod','755','/usr/bin/sample'],check=True,stdout=subprocess.DEVNULL)
rb=r/'build/bigsur-launchd-task-access/sample.readback'
subprocess.run([tool,str(img),'extract','/usr/bin/sample',str(rb)],check=True,stdout=subprocess.DEVNULL)
assert rb.read_bytes()==sample.read_bytes()
meta={'base_image':str(base),'base_sha256':hashlib.sha256(base.read_bytes()).hexdigest(),'image':str(img),
'image_sha256':hashlib.sha256(img.read_bytes()).hexdigest(),'sample_path':'/usr/bin/sample',
'sample_sha256':hashlib.sha256(sample.read_bytes()).hexdigest(),'readback_matches':True,
'taskgated_plist_variant':'original Apple plist plus RunAtLoad=true'}
(r/'logs/bigsur-launchd-task-access-root-01.json').write_text(json.dumps(meta,indent=2)+'\n')
print(json.dumps(meta,indent=2))
