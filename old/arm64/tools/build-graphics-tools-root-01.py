#!/usr/bin/env python3
"""Add byte-identical Apple inspection commands to a disposable ARM root."""
from pathlib import Path
import hashlib,json,shutil,subprocess
r=Path(__file__).resolve().parents[2]; a=r/"arm64"
source=a/"images/bigsur-sandbox-security-01.hfs"
image=a/"images/bigsur-graphics-tools-01.hfs"
build=a/"build/bigsur-graphics-tools-01"
build.mkdir(exist_ok=False)
assert not image.exists()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
expected="8000694ca0c5f209c7b8c7de889232d4f1bfd73aa0a72d51e9fc799866ce342d"
assert sha(source)==expected
dmg=a/"downloads/bigsur-11.6-20G165/BaseSystem.dmg"
assert sha(dmg)=="bde66a5fe1fc90cf4c3018733eeadf5c8e9224ffe7b424bc4028ccf53ca151d3"
shutil.copyfile(source,image)
tool=a/"build/libdmg-hfsplus/hfs/hfsplus"
commands=[]
def hfs(*args):
    cmd=list(map(str,[tool,image,*args]))
    run=subprocess.run(cmd,check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    commands.append({"command":cmd,"output":run.stdout})
for path in ["/usr/sbin","/System/Library/CoreServices"]:
    hfs("mkdir",path);hfs("chmod","755",path)
records=[]
for path in ["usr/sbin/ioreg","usr/sbin/sysctl","usr/bin/sw_vers",
             "System/Library/CoreServices/SystemVersion.plist"]:
    data=subprocess.check_output(["7z","x","-so",str(dmg),path])
    assert data
    local=build/Path(path).name
    local.write_bytes(data)
    destination="/"+path
    hfs("add",local,destination)
    hfs("chmod","644" if path.endswith(".plist") else "755",destination)
    readback=local.with_name(local.name+".readback")
    hfs("extract",destination,readback)
    assert readback.read_bytes()==data
    records.append({"dmg_member":path,"destination":destination,"bytes":len(data),"sha256":sha(local),"readback_sha256":sha(readback)})
assert sha(source)==expected
meta={"base":str(source),"base_sha256":expected,"image":str(image),"image_sha256":sha(image),
      "source_dmg":str(dmg),"source_dmg_sha256":sha(dmg),"files":records,
      "commands":commands,"scope":"Original Apple CLI inspection additions; partial launchd root; no GUI components installed"}
(build/"build.json").write_text(json.dumps(meta,indent=2)+"\n")
print(json.dumps({k:meta[k] for k in ["image","image_sha256","files"]},indent=2))
