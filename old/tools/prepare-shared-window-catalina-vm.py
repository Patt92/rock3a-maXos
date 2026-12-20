#!/usr/bin/env python3
"""Prepare an isolated regression VM around the separately cloned Catalina root."""
from pathlib import Path
import hashlib,json,re,shutil
root=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
source=win/'vmware/apple-services-smp-test2/apple-services-smp-test2.vmx'
dest=win/'vmware/shared-window-catalina-test';vmx=dest/'shared-window-catalina-test.vmx'
efi=root/'images/services-shared-window-catalina.vmdk'
if vmx.exists() or (dest/efi.name).exists():raise SystemExit('refusing to overwrite regression configuration/media')
if not (dest/'catalina-root.vmdk').is_file():raise SystemExit('complete the independent disk conversion first')
values={}
for line in source.read_text().splitlines():
    match=re.fullmatch(r'\s*([^=]+?)\s*=\s*"(.*)"\s*',line)
    if match:values[match[1].strip()]=match[2]
for key in list(values):
    if key.startswith(('uuid.','checkpoint.','numa.','ethernet0.generated','vm.lastPowerRequest','vmxstats.','policy.','vc.')) or key in ('nvram','extendedConfigFile','fileSearchPath','cleanShutdown','softPowerOff') or key.startswith('sata0:'):
        del values[key]
values.update({'displayName':'ravynOS shared-window Catalina regression','memsize':'4096','numvcpus':'1','cpuid.coresPerSocket':'1','serial0.fileName':r'\\.\pipe\ravynos-shared-window-cat','RemoteDisplay.vnc.port':'5931','sata0:0.present':'TRUE','sata0:0.fileName':efi.name,'sata0:0.deviceType':'disk','sata0:1.present':'TRUE','sata0:1.fileName':'catalina-root.vmdk','sata0:1.deviceType':'disk','nvram':'shared-window-catalina-test.nvram','uuid.action':'create','msg.autoAnswer':'TRUE'})
shutil.copy2(efi,dest/efi.name)
vmx.write_text(''.join(f'{key} = "{value}"\n' for key,value in values.items()))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'vmx':str(vmx),'vmx_sha256':sha(vmx),'source_configuration_sha256':sha(source),'boot_image_sha256':sha(dest/efi.name),'root_clone':'Stock vmware-vdiskmanager -r source -t 0 independent monolithicSparse copy; see shared-window-catalina-root-clone.log','vcpus':1,'memory_mb':4096,'pipe':values['serial0.fileName'],'vnc_port':5931,'runtime':'UNTESTED'}
out=root/'logs/shared-window-catalina-profile.json';out.write_text(json.dumps(report,indent=2)+'\n');shutil.copy2(out,win/'logs'/out.name)
print(json.dumps(report,indent=2))
