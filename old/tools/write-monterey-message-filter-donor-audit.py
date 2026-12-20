from pathlib import Path
import json,hashlib,struct
root=Path('/mnt/build/ravynOS')
out=root/'logs/monterey-message-filter-donor-audit-v1.json'
d=json.loads(out.read_text())
b=(root/'build/monterey-sandbox-analysis/Sandbox-monterey').read_bytes()
raw=b[d['descriptor']['file_offset']:d['descriptor']['file_offset']+56]
assert raw.hex()==d['descriptor']['raw_hex']
assert hashlib.sha256(b).hexdigest()==d['sha256']
assert struct.unpack('<7Q',raw)==(1,184886,186009,186252,186310,186906,187389)
files=['osfmk/kern/mach_filter.h','osfmk/ipc/mach_msg.c','osfmk/ipc/ipc_service_port.c','osfmk/ipc/ipc_kmsg.c','osfmk/ipc/mach_port.c','osfmk/mach/port.h','osfmk/kern/task.c','bsd/kern/kern_proc.c']
d['reference_source_sha256']={f:hashlib.sha256((root/'src/apple-xnu-8020.140.41-reference'/f).read_bytes()).hexdigest() for f in files}
d['evidence_sha256']=hashlib.sha256((root/d['evidence_file']).read_bytes()).hexdigest()
out.write_text(json.dumps(d,indent=2)+'\n')
lines=['# Monterey donor message-filter audit','',
'Static audit of exact Sandbox-monterey SHA256 '+d['sha256']+'. No target execution, source changes, VM changes or native acceptance. Complete JSON: '+out.name+'. REA evidence: '+d['evidence_file']+'. Session closed.','',
'## Descriptor and typed contract','',
'56-byte v1 descriptor at VA/file0x52be0; raw-file bytes independently verified. Version uint32+padding followed by six8-byte pointers. Types come from pinned XNU8020.140.41; actual donor symbol/body/address corroborates each slot.','',
'|Offset|Callback|Address|Evidence|','|---|---|---|---|']
for c in d['callbacks']:
 lines.append('|'+str(c['offset'])+'|'+c['name']+'|'+c['address']+'|'+c['evidence']+'|')
lines+=['','## Ownership and decisions','']
lines+=['- '+x for x in d['labels']['observed']]
lines+=['','Kernel must retain nonNULL labels while holding the port lock, unlock, then call fetch/derive/get-connection. Those callbacks consume references. Do not release a second time after callback. Port deallocation detaches under lock, then deallocates outside lock. Allocation/translation failure paths require exactly balanced release.','',
'Service info is256bytes: name[255] at0 and domain byte0xff. Reference requires NUL within first255bytes. Donor domains1/2/5 allocate service role2;7 bootstrap role1; other domains fail5. Donor object is168bytes, role+4, service domain+0x98/name+0xa0; connection policies+8/+0x10 and retained parent+0x18.','',
'## Actual process-flag callers','']
for c in d['proc_flag_calls']['callers']:
 lines.append('- '+c['function']+' call'+c['callsite']+': '+c['observed']+' Evidence '+c['evidence']+'.')
lines+=['','Reference proc flag setter returns errno, rejects NULLproc, and updates task flag. Fork and exec transfer preserve it. Registration itself returns Mach status, validates all v1 callbacks, rejects duplicates. Donor policy-init calls registration at0xa3e6 and ignores return; backend must actually install valid callbacks.','',
'## Enforcement boundary','']
lines+=['- '+x for x in d['reference_enforcement']['observed']]
lines+=['','## Legacy integration constraints','',d['legacy_boundary']['observed'],'']
lines+=['- '+x for x in d['legacy_boundary']['needed']]
lines+=['','## Gaps that must not be papered over','']
lines+=['- '+x for x in d['labels']['limitations']]
lines+=['- '+x for x in d['limitations']]
(root/'logs/monterey-message-filter-donor-audit-v1.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({'json':str(out),'markdown':'logs/monterey-message-filter-donor-audit-v1.md','descriptor_raw_verified':True,'evidence_sha256':d['evidence_sha256']}))