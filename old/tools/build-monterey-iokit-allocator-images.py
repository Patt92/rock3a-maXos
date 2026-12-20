from pathlib import Path
import subprocess,json,hashlib,shutil,re
r=Path("/mnt/build/ravynOS")
def run(*args):subprocess.run(list(map(str,args)),check=True)
run("python3",r/"tools/build-efi-image.py","--loader",r/"build/monterey-root-paniclog-BOOTX64.EFI","--cache",r/"images/kernelcache-monterey-iokit-allocator-fat","--plist",r/"build/monterey-actual-root-uuid.plist","--name","services-monterey-iokit-allocator")
raw=r/"images/monterey-iokit-allocator-utils.raw";vmdk=raw.with_suffix(".vmdk")
assert not raw.exists() and not vmdk.exists()
with raw.open("xb") as f:f.truncate(16*1024*1024)
run("mkfs.fat","-F","16","-n","RAVYNUTIL",raw)
files=[r/"build/task-read-probe/task-read-probe",r/"build/dispatch-mach-probe/dispatch-mach-probe",r/"build/proc-info-extended-probe/proc-info-probe",r/"build/iopol-lowspace-probe-v2/iopol-probe",r/"build/mac-v80-probe/mac-v80-probe"]
for p in files:run("mcopy","-i",raw,p,"::/"+p.name)
run("qemu-img","convert","-m","1","-f","raw","-O","vmdk","-o","subformat=monolithicSparse",raw,vmdk)
run("qemu-img","check",vmdk)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(r/"logs/monterey-iokit-allocator-utils.json").write_text(json.dumps({"image":str(vmdk),"sha256":sha(vmdk),"inputs":{str(p):sha(p) for p in files},"runtime":"UNTESTED"},indent=2)+"\n")
w=Path("/mnt/c/Users/Whoever/Documents/ravynOS/vmware/monterey-actual-root-cachepath")
for p in [r/"images/services-monterey-iokit-allocator.vmdk",vmdk]:shutil.copy2(p,w/p.name)
vmx=w/"monterey-actual-root-cachepath.vmx";s=vmx.read_text()
assert 'services-monterey-donor-map.vmdk' in s and 'monterey-donor-map-utils.vmdk' in s
s=s.replace('services-monterey-donor-map.vmdk','services-monterey-iokit-allocator.vmdk').replace('monterey-donor-map-utils.vmdk','monterey-iokit-allocator-utils.vmdk');vmx.write_text(s)
print("Prepared exact experimental VM for iokit-allocator diagnostic.")