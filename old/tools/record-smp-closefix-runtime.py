#!/usr/bin/env python3
"""Record bounded eight-CPU close-fix/power-policy tests without promoting the baseline."""
from pathlib import Path
import hashlib,json,re,shutil
root=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS');logs=root/'logs'
names=['smp-closefix-nosleep-acceptance.log','smp-closefix-nosleep-native-reboot.log','smp-closefix-nosleep-after-reboot.log']
for name in names:shutil.copy2(win/'logs'/name,logs/name)
texts=[(logs/name).read_text(errors='replace').replace('\r','') for name in names]
checks={};samples={}
for label,text in (('before_reboot',texts[0]),('after_reboot',texts[2])):
    rows=[dict(zip(('logical','samples','user_ticks_delta','system_ticks_delta'),map(int,values))) for values in re.findall(r'^SMP-CPU logical=(\d+) samples=(\d+) user_ticks_delta=(\d+) system_ticks_delta=(\d+)$',text,re.M)]
    samples[label]=rows
    checks[label+'_all_eight_execute']=len(rows)==8 and {r['logical'] for r in rows}==set(range(8)) and all(r['samples']>0 and r['user_ticks_delta']>0 for r in rows)
    checks[label+'_acceptance_exit0']='\nSMP-ACCEPTANCE PASS invalid_cpu_samples=0\n' in text and '\nMATRIX_STATUS=0\n' in text
    checks[label+'_abi_counts']=bool(re.search(r'^SMP-ABI expected=8 ncpu=8 logical_max=8 physical_max=8 active=8 commpage_logical=8 commpage_physical=8 commpage_active=8$',text,re.M))
    checks[label+'_automatic_sleep_off']=all(re.search(r'^\s*'+setting+r'\s+0$',text,re.M) for setting in ('sleep','displaysleep','disksleep'))
checks['gui_typed_marker_read_from_file']='smp closefix nosleep proof 20261020' in texts[0]
hashes=[re.findall(r'^[0-9a-f]{32}$',text,re.M) for text in (texts[1],texts[2])]
checks['file_md5_persists_native_reboot']=bool(hashes[0] and hashes[1] and hashes[0][0]==hashes[1][0])
checks['native_hfs_unmount_and_efi_reentry']='hfs: unmount initiated on RavynCatalina' in texts[1] and '\ndone\n' in texts[1] and 'MACH Reboot' in texts[1] and 'RAVYN EFI entry' in texts[1]
vm=win/'vmware/apple-services-smp-test2';boot=vm/'services-smp-framebuffer-close-v2.vmdk'
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
report={'scope':'Eight-CPU native execution, GUI save and disk/policy persistence across one native reboot; not repeated startup, post-reboot GUI or WindowServer-restart acceptance','checks':checks,'passed':all(bool(x) for x in checks.values()),'per_cpu':samples,'saved_file_md5':hashes[0][0] if hashes[0] else None,'boot_image_sha256':sha(boot),'logs_sha256':{name:sha(logs/name) for name in names},'limitations':['Manual system sleep/resume unsupported: ACPICPU::haltCPU remains a stub.','2 GiB task cap is bounded and profile-specific.','Corrected graphics family remains isolated; baseline unchanged.','Repeated cold boots, corrected-family controlled WindowServer recovery and post-reboot GUI interaction remain required.']}
restart_name='smp-closefix-nosleep-controlled-restart.log'
recovery_name='smp-closefix-nosleep-recovery-file-halt.log'
if (win/'logs'/restart_name).exists() and (win/'logs'/recovery_name).exists():
    for name in (restart_name,recovery_name):shutil.copy2(win/'logs'/name,logs/name)
    restart=(logs/restart_name).read_text(errors='replace').replace('\r','')
    recovery=(logs/recovery_name).read_text(errors='replace').replace('\r','')
    checks['controlled_restart_clears_owner']='RAVYN-IOFB-CLOSE display-A owner_cleared=1' in restart
    checks['replacement_windowserver']=bool(re.search(r'^\s*473\s+88\s+.*/WindowServer$',restart,re.M))
    checks['recovered_gui_edit_saved']='windowserver recovery verified 20261020' in recovery and '\nRECOVERY_FILE_EXIT=0\n' in recovery
    checks['clean_native_halt_after_recovery']='hfs: unmount initiated on RavynCatalina' in recovery and '\nCPU halted\n' in recovery
    report['passed']=all(bool(value) for value in checks.values())
    report['scope']='Eight-CPU cold desktop/save, native reboot/per-core/disk-policy persistence, and one controlled WindowServer restart with a recovered GUI edit and clean native halt; repeated startup reliability remains open.'
    report['limitations'][-1]='Additional cold-boot/matrix regression and longer stress remain required before baseline promotion.'
    report['logs_sha256'].update({name:sha(logs/name) for name in (restart_name,recovery_name)})
out=logs/'smp-closefix-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n');shutil.copy2(out,win/'logs'/out.name)
print(json.dumps({'checks':checks,'passed':report['passed'],'saved_file_md5':report['saved_file_md5'],'boot_image_sha256':report['boot_image_sha256']},indent=2))
if not report['passed']:raise SystemExit(1)
