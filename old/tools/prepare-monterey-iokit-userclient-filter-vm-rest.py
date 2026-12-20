from pathlib import Path
import hashlib,json,shutil,uuid
r=Path('/mnt/build/ravynOS')
vmparent=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware/monterey-actual-root-cachepath')
vmdir=vmparent.parent/'monterey-iokit-userclient-filter'
overlay=vmparent/'monterey-root-cachepath-userclient-filter.vmdk'
assert overlay.is_file() and vmdir.is_dir() and not any(vmdir.iterdir())
assert json.loads(__import__('subprocess').check_output(['qemu-img','info','--output=json',overlay],text=True)).get('backing-filename')=='monterey-root-cachepath.vmdk'
s=(vmparent/'monterey-actual-root-cachepath.vmx').read_text().splitlines()
def set_line(prefix,new):
 matches=[i for i,x in enumerate(s) if x.startswith(prefix)]
 if len(matches)!=1: raise SystemExit(f'VMX line mismatch for {prefix!r}: {len(matches)}')
 s[matches[0]]=new
set_line('displayName = ', 'displayName = "ravynOS Monterey IOUserClient filter test"')
set_line('serial0.fileName = ', r'serial0.fileName = "\\.\pipe\ravynos-monterey-iokit-userclient-filter"')
set_line('RemoteDisplay.vnc.port = ', 'RemoteDisplay.vnc.port = "5935"')
set_line('sata0:0.fileName = ', 'sata0:0.fileName = "services-monterey-iokit-userclient-filter.vmdk"')
set_line('sata0:1.fileName = ', r'sata0:1.fileName = "..\monterey-actual-root-cachepath\monterey-root-cachepath-userclient-filter.vmdk"')
set_line('sata0:2.fileName = ', 'sata0:2.fileName = "monterey-iokit-userclient-filter-utils.vmdk"')
set_line('nvram = ', 'nvram = "monterey-iokit-userclient-filter.nvram"')
s=[x for x in s if not x.startswith(('uuid.bios = ','uuid.location = '))]
s=[x.replace('extendedConfigFile = "monterey-actual-root-cachepath.vmxf"','extendedConfigFile = "monterey-iokit-userclient-filter.vmxf"').replace('vmxstats.filename = "monterey-root-cachepath.scoreboard"','vmxstats.filename = "monterey-iokit-userclient-filter.scoreboard"') for x in s]
raw=bytes([0x56,0x4d])+uuid.uuid4().bytes[2:]
fmt=' '.join(f'{x:02x}' for x in raw[:8])+'-'+' '.join(f'{x:02x}' for x in raw[8:])
s += ['',f'uuid.bios = "{fmt}"',f'uuid.location = "{fmt}"']
vmx=vmdir/'monterey-iokit-userclient-filter.vmx'
vmx.write_text('\n'.join(s)+'\n')
shutil.copy2(vmparent/'monterey-root-cachepath.nvram',vmdir/'monterey-iokit-userclient-filter.nvram')
shutil.copy2(r/'images/services-monterey-iokit-userclient-filter.vmdk',vmdir/'services-monterey-iokit-userclient-filter.vmdk')
shutil.copy2(r/'images/monterey-iokit-allocator-utils.vmdk',r/'images/monterey-iokit-userclient-filter-utils.vmdk')
shutil.copy2(r/'images/monterey-iokit-userclient-filter-utils.vmdk',vmdir/'monterey-iokit-userclient-filter-utils.vmdk')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest={'vmx':str(vmx),'overlay':str(overlay),'root_parent':str(vmparent/'monterey-root-cachepath.vmdk'),'overlay_info':json.loads(__import__('subprocess').check_output(['qemu-img','info','--output=json',overlay],text=True)),'files':{str(p):sha(p) for p in [overlay,vmx,vmdir/'monterey-iokit-userclient-filter.nvram',vmdir/'services-monterey-iokit-userclient-filter.vmdk',vmdir/'monterey-iokit-userclient-filter-utils.vmdk']},'runtime':'UNTESTED'}
(r/'logs/monterey-iokit-userclient-filter-vm.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps(manifest,indent=2))
