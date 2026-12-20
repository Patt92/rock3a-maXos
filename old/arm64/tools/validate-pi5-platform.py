#!/usr/bin/env python3
"""Evidence gate for platform attachment/core model only, not full OS boot."""
from pathlib import Path
import json,re,hashlib,subprocess
r=Path(__file__).resolve().parents[2];a=r/'arm64';runs=[]
for name in ['pi5-core-03-cold-b','pi5-core-03-cold-c']:
 p=a/'logs'/(name+'.json');m=json.loads(p.read_text());u=m['uart'];state=m['kernel_state']
 def value(k):return int(re.search(r': (0x[0-9a-f]+)',state[k])[1],16)
 assert 'RavynBCMPlatform: attached to ravyn,pi5-core' in u
 assert 'RavynBCMPlatform: finalized 1 discovered/capped CPUs' in u
 assert 'Unable to find driver for this platform' not in u
 assert 'Error unserializing built-in personalities' not in u
 assert 'bsd_init: calling psem_lock_init' in u
 assert 'pthread kernel extension not loaded' in u
 assert len(m['cpu_properties'])==4
 assert [v['mp-affinity'] for v in m['cpu_properties']]==[0,256,512,768]
 assert all(v['cntfrq']==54000000 for v in m['cpu_properties'])
 assert value('_mem_size')==value('_gPhysSize')==value('_max_mem')==8*1024**3
 assert value('_page_size')==16384 and value('_page_shift')==14
 assert value('_ravyn_gic_timer_irqs')>0
 trace=(a/'logs'/(name+'-trace.log')).read_text();assert 'Taking exception 5 [IRQ]' in trace
 tree=(a/'logs'/(name+'-memory-tree.txt')).read_text()
 assert '0000000000000000-00000001ffffffff' in tree
 for address in ['000000107d001000','000000107fff9000','000000107fffa000']:assert address in tree
 runs.append({'name':name,'timer_irqs':value('_ravyn_gic_timer_irqs'),'kernel_sha256':m['inputs']['kernel_sha256'],'evidence_sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
control=json.loads((a/'logs/pi5-gic-control.json').read_text());assert control['exit']==0 and 'real GICv2 PPI30' in control['stdout']
pi3=json.loads((a/'logs/platform-pi3-regression-01.json').read_text());assert 'RavynBCMPlatform: attached to bcm2837' in pi3['uart'] and 'pthread kernel extension not loaded' in pi3['uart']
q=a/'tools/qemu-source';patch=subprocess.check_output(['git','-C',str(q),'diff','--','hw/arm/virt.c'],text=True);(a/'docs/qemu-pi5-core.patch').write_text(patch)
subprocess.run(['git','-C',str(q),'diff','--check'],check=True)
report={'acceptance':'PASS: device-tree platform attachment and Pi5 core development model only','full_os_boot':False,'active_darwin_cpus':1,'qemu_cpus':4,'ram_bytes':8*1024**3,'software_page_bytes':16384,'runs':runs,'qemu_base_commit':subprocess.check_output(['git','-C',str(q),'rev-parse','HEAD'],text=True).strip(),'qemu_patch_sha256':hashlib.sha256(patch.encode()).hexdigest(),'qemu_binary_sha256':hashlib.sha256((a/'build/qemu-pi5-core/qemu-system-aarch64').read_bytes()).hexdigest(),'next_blocker':'pthread kernel extension is not linked/registered','missing_emulation':['RP1','BCM2712 storage','VideoCore VII/HDMI','board EEPROM/firmware/PMIC','native Pi5 PCIe/USB/Ethernet'],'unimplemented':['secondary CPU startup','Darwin storage/rootfs','PID1/interactive shell','macOS ARM applications']}
(a/'logs/pi5-platform-acceptance.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))