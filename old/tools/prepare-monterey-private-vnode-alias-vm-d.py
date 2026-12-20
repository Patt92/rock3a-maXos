#!/usr/bin/env python3
"""Prepare an isolated stock-VMware Monterey sysctl diagnostic profile."""
from pathlib import Path
import hashlib, json, re, shutil, subprocess, uuid
ROOT=Path('/mnt/build/ravynOS')
VMWARE=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware')
PARENT=VMWARE/'monterey-actual-root-cachepath'
TEMPLATE_DIR=VMWARE/'monterey-logd-mac-policy-attribution-20261022-c'
VM_NAME='monterey-private-vnode-alias-20261022-d'
VM_DIR=VMWARE/VM_NAME
BASE=PARENT/'monterey-root-cachepath.vmdk'
PARENT_OVERLAY=PARENT/'monterey-root-runningboard-singleuser-20261022-g.vmdk'
OVERLAY=PARENT/'monterey-root-private-vnode-alias-20261022-d.vmdk'
SERVICES=ROOT/'images/services-monterey-private-vnode-alias-multiuser-20261022-d.vmdk'
UTILS_SOURCE=TEMPLATE_DIR/'monterey-logd-mac-policy-attribution-utils.vmdk'
NVRAM_SOURCE=TEMPLATE_DIR/'monterey-logd-mac-policy-attribution-20261022-c.nvram'
TEMPLATE=TEMPLATE_DIR/'monterey-logd-mac-policy-attribution-20261022-c.vmx'
REPORT=ROOT/'logs/monterey-private-vnode-alias-20261022-d-vm.json'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
for p in (BASE,PARENT_OVERLAY,SERVICES,UTILS_SOURCE,NVRAM_SOURCE,TEMPLATE): assert p.is_file(), f'missing {p}'
assert not VM_DIR.exists() and not OVERLAY.exists() and not REPORT.exists()
# The preserved base is a 29 GB VMDK on the Windows-mounted workspace. Avoid a full 9P hash for this read-only safety check.
base_before=(BASE.stat().st_size,BASE.stat().st_mtime_ns)
parent_info=json.loads(subprocess.check_output(['qemu-img','info','--output=json',str(PARENT_OVERLAY)],text=True))
assert parent_info['format']=='vmdk' and parent_info['virtual-size']==137438953472
subprocess.run(['qemu-img','create','-f','vmdk','-F','vmdk','-b',PARENT_OVERLAY.name,OVERLAY.name],cwd=PARENT,check=True,stdout=subprocess.PIPE,text=True)
VM_DIR.mkdir()
service_copy=VM_DIR/SERVICES.name
utils_copy=VM_DIR/'monterey-private-vnode-alias-utils.vmdk'
nvram_copy=VM_DIR/(VM_NAME+'.nvram')
for src,dst in ((SERVICES,service_copy),(UTILS_SOURCE,utils_copy),(NVRAM_SOURCE,nvram_copy)): shutil.copy2(src,dst)
vmx=VM_DIR/(VM_NAME+'.vmx')
text=TEMPLATE.read_text()
def set_value(key,value):
    global text
    pattern=r'(?m)^'+re.escape(key)+r' = .*?$'
    text,count=re.subn(pattern,lambda _m:key+' = "'+value+'"',text)
    assert count==1,(key,count)
set_value('displayName','ravynOS Monterey private vnode alias multiuser diagnostic')
set_value('serial0.fileName',r'\\.\pipe\ravynos-'+VM_NAME)
set_value('RemoteDisplay.vnc.port','5951')
set_value('sata0:0.fileName',service_copy.name)
set_value('sata0:1.fileName','..\\monterey-actual-root-cachepath\\'+OVERLAY.name)
set_value('sata0:2.fileName',utils_copy.name)
set_value('nvram',nvram_copy.name)
set_value('extendedConfigFile',VM_NAME+'.vmxf')
set_value('vmxstats.filename',VM_NAME+'.scoreboard')
raw=bytes([0x56,0x4d])+uuid.uuid4().bytes[2:]
formatted=' '.join(f'{x:02x}' for x in raw[:8])+'-'+' '.join(f'{x:02x}' for x in raw[8:])
set_value('uuid.bios',formatted)
set_value('uuid.location',formatted)
vmx.write_text(text)
info=json.loads(subprocess.check_output(['qemu-img','info','--output=json',str(OVERLAY)],text=True))
assert info.get('backing-filename')==PARENT_OVERLAY.name,(info.get('backing-filename'),PARENT_OVERLAY.name)
assert 'guestOS = "other-64"' in text and 'firmware = "efi"' in text
assert 'sata0:0.fileName = "'+service_copy.name+'"' in text
assert 'sata0:1.fileName = "..\\monterey-actual-root-cachepath\\'+OVERLAY.name+'"' in text
assert 'RemoteDisplay.vnc.port = "5948"' in text
assert (BASE.stat().st_size,BASE.stat().st_mtime_ns)==base_before
subprocess.run(['qemu-img','check',str(OVERLAY)],check=True,stdout=subprocess.PIPE,text=True)
files=[vmx,OVERLAY,service_copy,utils_copy,nvram_copy]
report={'status':'PREPARED; not started','vm_name':VM_NAME,'vmx':str(vmx),'vnc_port':5948,'serial_pipe':r'\\.\pipe\ravynos-'+VM_NAME,'guest_type':'other-64','unlocker_used':False,'root_base':str(BASE),'root_base_unchanged':True,'root_parent_overlay':str(PARENT_OVERLAY),'root_overlay':str(OVERLAY),'root_overlay_info':info,'inputs':{str(p):sha(p) for p in (SERVICES,UTILS_SOURCE,NVRAM_SOURCE,TEMPLATE)},'files':{str(p):{'bytes':p.stat().st_size,'sha256':sha(p)} for p in files}}
REPORT.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
