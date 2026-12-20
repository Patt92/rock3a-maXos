from pathlib import Path
import hashlib,json,shutil,subprocess,uuid,re
r=Path('/mnt/build/ravynOS')
vmparent=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware/monterey-actual-root-cachepath')
vmroot=vmparent.parent
vmdir=vmroot/'monterey-iokit-userclient-filter'
overlay=vmparent/'monterey-root-cachepath-userclient-filter.vmdk'
assert vmparent.exists() and not vmdir.exists() and not overlay.exists()
base=vmparent/'monterey-root-cachepath.vmdk'
subprocess.run(['qemu-img','create','-f','vmdk','-F','vmdk','-b',base.name,overlay.name],cwd=vmparent,check=True)
info=json.loads(subprocess.check_output(['qemu-img','info','--output=json',overlay],text=True))
assert info.get('backing-filename')=='monterey-root-cachepath.vmdk'
vmdir.mkdir()
source_vmx=vmparent/'monterey-actual-root-cachepath.vmx'
s=source_vmx.read_text()
def replace_one(old,new):
 global s
 if s.count(old)!=1: raise SystemExit(f'VMX anchor mismatch for {old!r}: {s.count(old)}')
 s=s.replace(old,new,1)
replace_one('displayName = "ravynOS Monterey actual-root cache-path test"','displayName = "ravynOS Monterey IOUserClient filter test"')
replace_one('serial0.fileName = "\\\\.\\pipe\\\\ravynos-monterey-cachepath"','serial0.fileName = "\\\\.\\pipe\\\\ravynos-monterey-iokit-userclient-filter"')
replace_one('RemoteDisplay.vnc.port = "5934"','RemoteDisplay.vnc.port = "5935"')
replace_one('sata0:0.fileName = "services-monterey-iokit-allocator.vmdk"','sata0:0.fileName = "services-monterey-iokit-userclient-filter.vmdk"')
replace_one('sata0:1.fileName = "monterey-root-cachepath.vmdk"','sata0:1.fileName = "..\\\\monterey-actual-root-cachepath\\\\monterey-root-cachepath-userclient-filter.vmdk"')
replace_one('sata0:2.fileName = "monterey-iokit-allocator-utils.vmdk"','sata0:2.fileName = "monterey-iokit-userclient-filter-utils.vmdk"')
replace_one('nvram = "monterey-root-cachepath.nvram"','nvram = "monterey-iokit-userclient-filter.nvram"')
s=s.replace('extendedConfigFile = "monterey-actual-root-cachepath.vmxf"','extendedConfigFile = "monterey-iokit-userclient-filter.vmxf"')
s=s.replace('vmxstats.filename = "monterey-root-cachepath.scoreboard"','vmxstats.filename = "monterey-iokit-userclient-filter.scoreboard"')
s=s.replace('uuid.bios = "56 4d c0 55 5c 98 ec 8c-df b6 12 ef 07 4a e9 a1"\nuuid.location = "56 4d c0 55 5c 98 ec 8c-df b6 12 ef 07 4a e9 a1"','')
raw=bytes([0x56,0x4d])+uuid.uuid4().bytes[2:]
fmt=' '.join(f'{x:02x}' for x in raw[:8])+'-'+' '.join(f'{x:02x}' for x in raw[8:])
s += f'\nuuid.bios = "{fmt}"\nuuid.location = "{fmt}"\n'
(vmdir/'monterey-iokit-userclient-filter.vmx').write_text(s)
shutil.copy2(vmparent/'monterey-root-cachepath.nvram',vmdir/'monterey-iokit-userclient-filter.nvram')
shutil.copy2(r/'images/services-monterey-iokit-userclient-filter.vmdk',vmdir/'services-monterey-iokit-userclient-filter.vmdk')
shutil.copy2(r/'images/monterey-iokit-allocator-utils.vmdk',r/'images/monterey-iokit-userclient-filter-utils.vmdk')
shutil.copy2(r/'images/monterey-iokit-userclient-filter-utils.vmdk',vmdir/'monterey-iokit-userclient-filter-utils.vmdk')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest={'vmx':str(vmdir/'monterey-iokit-userclient-filter.vmx'),'overlay':str(overlay),'overlay_info':info,'files':{str(p):sha(p) for p in [overlay,vmdir/'monterey-iokit-userclient-filter.vmx',vmdir/'monterey-iokit-userclient-filter.nvram',vmdir/'services-monterey-iokit-userclient-filter.vmdk',vmdir/'monterey-iokit-userclient-filter-utils.vmdk']},'runtime':'UNTESTED'}
(r/'logs/monterey-iokit-userclient-filter-vm.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps(manifest,indent=2))
