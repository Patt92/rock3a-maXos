#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,re,shutil,subprocess,uuid
ROOT=Path('/mnt/build/ravynOS')
WIN=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware')
PARENT=WIN/'monterey-actual-root-cachepath'
VM_NAME='monterey-opendirectory-dyld-trace-inspect-singleuser-20261022-k'
VM_DIR=WIN/VM_NAME
BASE=PARENT/'monterey-root-cachepath.vmdk'
PARENT_OVERLAY=PARENT/'monterey-root-opendirectory-dyld-trace-multiuser-20261022-j.vmdk'
OVERLAY=PARENT/'monterey-root-opendirectory-dyld-trace-inspect-singleuser-20261022-k.vmdk'
TEMPLATE_DIR=WIN/'monterey-opendirectory-unified-log-inspect-20261022-e'
TEMPLATE=TEMPLATE_DIR/'monterey-opendirectory-unified-log-inspect-20261022-e.vmx'
NVRAM_SOURCE=TEMPLATE_DIR/'monterey-opendirectory-unified-log-inspect-20261022-e.nvram'
UTILS_SOURCE=TEMPLATE_DIR/'monterey-opendirectory-unified-log-inspect-utils.vmdk'
SERVICES=ROOT/'images/services-monterey-private-vnode-alias-singleuser-20261022-d.vmdk'
REPORT=ROOT/'logs/monterey-opendirectory-dyld-trace-inspect-singleuser-20261022-k-vm.json'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
assert all(p.is_file() for p in [BASE,PARENT_OVERLAY,TEMPLATE,NVRAM_SOURCE,UTILS_SOURCE,SERVICES])
assert not any(p.exists() for p in [VM_DIR,OVERLAY,REPORT])
parent_check=subprocess.run(['qemu-img','check',str(PARENT_OVERLAY)],capture_output=True,text=True,check=True)
base_before=(BASE.stat().st_size,BASE.stat().st_mtime_ns)
subprocess.run(['qemu-img','create','-f','vmdk','-F','vmdk','-b',PARENT_OVERLAY.name,OVERLAY.name],cwd=PARENT,check=True,stdout=subprocess.PIPE,text=True)
VM_DIR.mkdir()
services=VM_DIR/SERVICES.name
utils=VM_DIR/'monterey-opendirectory-dyld-trace-inspect-utils.vmdk'
nvram=VM_DIR/(VM_NAME+'.nvram')
for src,dst in ((SERVICES,services),(UTILS_SOURCE,utils),(NVRAM_SOURCE,nvram)): shutil.copy2(src,dst)
vmx=VM_DIR/(VM_NAME+'.vmx')
text=TEMPLATE.read_text()
def set_value(key,value):
    global text
    text,count=re.subn(r'(?m)^'+re.escape(key)+r' = .*?$',lambda _m:key+' = "'+value+'"',text)
    assert count==1,(key,count)
BS=chr(92)
set_value('displayName','ravynOS Monterey OpenDirectory dyld trace inspection single-user')
set_value('serial0.fileName',BS*2+'.'+BS+'pipe'+BS+'ravynos-'+VM_NAME)
set_value('RemoteDisplay.vnc.port','5958')
set_value('sata0:0.fileName',services.name)
set_value('sata0:1.fileName','..'+BS+'monterey-actual-root-cachepath'+BS+OVERLAY.name)
set_value('sata0:2.fileName',utils.name)
set_value('nvram',nvram.name)
set_value('extendedConfigFile',VM_NAME+'.vmxf')
set_value('vmxstats.filename',VM_NAME+'.scoreboard')
raw_uuid=bytes([0x56,0x4d])+uuid.uuid4().bytes[2:]
formatted=' '.join(f'{x:02x}' for x in raw_uuid[:8])+'-'+' '.join(f'{x:02x}' for x in raw_uuid[8:])
set_value('uuid.bios',formatted)
set_value('uuid.location',formatted)
vmx.write_text(text)
info=json.loads(subprocess.check_output(['qemu-img','info','--output=json',str(OVERLAY)],text=True))
assert info.get('backing-filename')==PARENT_OVERLAY.name
assert 'guestOS = "other-64"' in text and 'firmware = "efi"' in text
assert 'numvcpus = "4"' in text and 'memsize = "8192"' in text
assert 'mks.enable3d = "FALSE"' in text and 'RemoteDisplay.vnc.port = "5958"' in text
assert (BASE.stat().st_size,BASE.stat().st_mtime_ns)==base_before
check=subprocess.run(['qemu-img','check',str(OVERLAY)],check=True,capture_output=True,text=True)
files=[vmx,OVERLAY,services,utils,nvram]
report={'status':'PREPARED; not started','vm_name':VM_NAME,'vmx':str(vmx),'serial_pipe':'ravynos-'+VM_NAME,'vnc_port':5958,'unlocker_used':False,'efi_disk':str(SERVICES),'efi_disk_sha256':sha(SERVICES),'root_base':str(BASE),'root_base_bytes':base_before[0],'root_base_mtime_ns':base_before[1],'root_base_unchanged':True,'root_parent_overlay':str(PARENT_OVERLAY),'parent_overlay_check':parent_check.stdout.strip(),'root_overlay':str(OVERLAY),'root_overlay_info':info,'root_overlay_check':check.stdout.strip(),'files':{str(p):{'bytes':p.stat().st_size,'sha256':sha(p)} for p in files}}
REPORT.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
