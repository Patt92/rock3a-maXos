#!/usr/bin/env python3
"""Collect verified staging checkpoints and the first failing Monterey dyld attempt."""
from pathlib import Path
import datetime,hashlib,json,re,shutil
root=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS');logs=root/'logs'
names=['monterey-hfs-alias-preflight.log','monterey-hfs-alias-create.log','monterey-hfs-alias-verify.log','monterey-data-seed-progress1.log','monterey-data-inode-independence.log','monterey-data-metadata-start.log','monterey-runtime-preflight.log','monterey-first-runtime-echo.log','monterey-runtime-trace-recovery.log']
for name in names:shutil.copy2(win/'logs'/name,logs/name)
text=lambda name:(logs/name).read_text(errors='replace').replace('\r','')
reports={name:json.loads((logs/(name+'.json')).read_text()) for name in ['monterey-system-extract-verification','monterey-system-metadata-verification','monterey-system-full-verification','monterey-data-metadata-verification','monterey-data-full-verification']}
checks={name:report.get('passed') is True for name,report in reports.items()}
paths=json.loads((logs/'monterey-firmlink-layout-audit.json').read_text())['entries'];expected={entry['path'] for entry in paths}
for phase,marker in [('preflight','PREFLIGHT'),('create','CREATE'),('verify','LOOKUP')]:
    found=re.findall(r'^ALIAS_'+marker+r'_PASS:(.+)$',text('monterey-hfs-alias-'+phase+'.log'),re.M)
    checks['hfs_alias_'+phase]=len(found)==17 and set(found)==expected
checks['genuine_ditto_exit0']='\nDATA_SEED_EXIT:0\n' in text('monterey-data-seed-progress1.log')
independent=text('monterey-data-inode-independence.log')
checks['data_files_independent']='\nDATA_MULTILINK_FIND_EXIT:0\n' in text('monterey-data-metadata-start.log') and not re.search(r'^/Volumes/System/Volumes/Data/|^find:',independent,re.M)
runtime=text('monterey-first-runtime-echo.log');identity=text('monterey-runtime-preflight.log')
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
report={'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'System archive checkpoint, independently seeded Data and ordinary HFS lookup aliases; not Monterey boot/app acceptance','checks':checks,'staging_checks_passed':all(checks.values()),'reports':reports,'storage_normalizations':['Expanded DAT contents without UF_COMPRESSED','HFS mtime second precision','17 ordinary symlinks implement HFS pathname lookups; not native APFS firmlinks','System read-back checkpoint precedes intentional Data/alias directory metadata changes'],'running_kernel_sha256':sha(logs/'kernel-syscall536-slide-state.bin'),'target_identity':{'product':'Monterey 12.7.6 / 21H1320','echo_md5':'37fe636932cdbae4a26d6d07b5d062e9','dyld_md5':'4b2b06d74b2610916c8a56a4a02b0eb1','identity_capture':str(logs/'monterey-runtime-preflight.log'),'identity_text_matched':'21H1320' in identity and '12.7.6' in identity},'first_runtime':{'dyld_executed':bool(re.search(r"dyld\[\d+\]: dyld cache '/System/Library/dyld/dyld_shared_cache_x86_64h' not loaded: syscall to map cache into shared region failed",runtime)),'echo_main_succeeded':bool(re.search(r'^RAVYN_MONTEREY_ECHO_PROBE$',runtime,re.M)),'echo_exit':re.findall(r'^MONTEREY_ECHO_EXIT:(\d+)$',runtime,re.M),'evidence':str(logs/'monterey-first-runtime-echo.log'),'kernel_survived':True,'cause_boundary':'The syscall source rejects chroot callers with EPERM; runtime errno not directly instrumented. The old shared-region window also excludes Monterey mappings. Next test requires actual-root boot and the new layout, not copying Catalina libSystem.'},'new_kernel_build_or_boot_accepted':False,'logs_sha256':{name:sha(logs/name) for name in names}}
out=logs/'monterey-staging-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n');shutil.copy2(out,win/'logs'/out.name)
print(json.dumps({'checks':checks,'staging_checks_passed':report['staging_checks_passed'],'first_runtime':report['first_runtime']},indent=2))
if not report['staging_checks_passed']:raise SystemExit(1)
