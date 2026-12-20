from pathlib import Path
import hashlib,json
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');p=w/'logs/monterey-keystore-single-storage-20261024-aa-serial.raw';s=p.read_text(errors='replace').replace('\r','')
ids=['keystore_registry_aa','native_der_aa','sandbox_profile_evidence_aa','taskname_observer_read_aa','PIDFORTASKBASELINEAA_native_probe','pidfortask_observer_read_aa','halt_keystore_aa'];sections={}
for name in ids:
 a=s.rfind('RAVYN_CMD_BEGIN:'+name+'\n');b=s.find('RAVYN_CMD_END:'+name+' code=',a);assert a>=0 and b>a,name;sections[name]=s[a:s.find('\n',b)+1]
assert 'registered, matched, active' in sections['keystore_registry_aa'] and 'class AppleKeyStore' in sections['keystore_registry_aa']
assert 'SECURITY_TASKNAME_RESULT kr=0' in sections['taskname_observer_read_aa']
assert 'SECURITY_PIDFORTASK_RESULT kr=5' in sections['pidfortask_observer_read_aa'] and 'output_port=4294967295' in sections['pidfortask_observer_read_aa']
assert 'checks=23 failures=4 result=FAIL' in sections['PIDFORTASKBASELINEAA_native_probe']
report={'vm':'monterey-keystore-single-storage-20261024-aa','cache_sha256':'81c0485d4177500f1bd9b48649a7548484a7a899e22b9a96b765828afb51c6d3','serial_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'sections':sections,'verified':'Single existing source IOStorageFamily2.1 permits normal RavynAHCI SATA disk/root attachment with original AppleKeyStore dependency closure. Genuine AppleKeyStore registered/matched/active and receives real requests. Bluetooth controller, DER probe and AVX1/2 remain working. Native sync, HFS unmount and CPU halted observed.','failures':'secd sandbox denies file-write-create under private/var/root/Library/Keychains; its genuine profile uses _HOME. AppleKeyStore session/keybag calls return errors. Genuine securityd obtains task-name port successfully, then pid_for_task returns5 and output -1. Native probe shows four failures: NAME and READ identity for self and child; CONTROL and all negative boundaries pass.','observer_note':'The pid_for_task observer inherits old generic labels: output_port4294967295 represents signed output PID -1. target_pid label contains the low bits of the output pointer and must not be interpreted as a PID. Actual input name and result are valid. Both observers restored exception/debug state.','source_fix_pending_runtime':'New locked NAME converter plus PID lookup using it, matching Monterey behavior, without broadening inspect/control converters. Kernel compiles and cache links; not yet runtime accepted.','limitations':'Gray frame only. No Monterey desktop/input/downloaded GUI app acceptance. Sleep/resume unsupported. No sandbox rule weakening or fake keychain completion.'}
heading='### 2026-10-24 — AppleKeyStore and SATA coexist; securityd PID lookup ABI mismatch reproduced'
note='\n\n'+heading+'''

AA boots original AppleKeyStore closure while preserving exactly one source IOStorageFamily2.1 provider. RavynAHCI attaches both SATA disks; root mounts and genuine fsck completes. Actual AppleKeyStore service is registered/matched/active and receives requests. This resolves the storage-attachment failure of the older duplicate-provider experiment; it does not prove which earlier collision caused that failure. DER and AVX1/2 remain verified. Z and AA both completed native sync, HFS unmount and CPU halted before host stop.

Keychain initialization remains incomplete. Native sandbox logs identify secd file-write-create denial at /private/var/root/Library/Keychains/UUID, despite its genuine profile allowing _HOME/Library/Keychains. Existing HFS Data aliases and canonicalization require investigation; rules were not weakened. Genuine AppleKeyStore also returns session/keybag errors; published service alone is not functional keychain acceptance.

The separate securityd setupWithBootstrap failure is now narrowed by native hardware execution breakpoints. The audited client's task_name_for_pid succeeds and vends a real NAME port. The next pid_for_task returns KERN_FAILURE5 and PID -1. The focused native test reproduces four failures across NAME and READ identity for self/child while CONTROL works. All negative capability boundaries pass. Source confirms pid_for_task uses the INSPECT converter, which deliberately accepts only CONTROL in this kernel; Monterey uses a NAME converter. A focused four-file backport now compiles and links. It factors the existing NAME/READ/CONTROL identity conversion under the port lock and uses it only for PID lookup, preserving inspect/control restrictions. Runtime test next. Genuine securityd is not replaced or bypassed.

Evidence: logs/monterey-keystore-pid-baseline-20261024-aa.json, logs/monterey-pid-for-task-name-source-20261024.json and patches/monterey-pid-for-task-name-20261024.patch. New cache eba0570aaef7c93fea5a52e60b6cf2e20876847cdc93cb16dcec2efa51cc4c38; runtime untested at this checkpoint. No Monterey desktop/input/app acceptance. Overall goal active.
'''
for base in (r,w):
 (base/'logs/monterey-keystore-pid-baseline-20261024-aa.json').write_text(json.dumps(report,indent=2)+'\n')
 q=base/'NOTES.md';t=q.read_text();assert heading not in t;q.write_text(t+note)
 q=base/'PLAN.md';lines=q.read_text().splitlines()
 for i,line in enumerate(lines):
  if line.startswith('## Phase 3 '):lines[i]='## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: DER, Intel render-port, Bluetooth and AppleKeyStore service gates verified; SATA remains functional with one storage provider, AVX enabled. Genuine securityd PID lookup rejects NAME/READ ports; native failure reproduced and focused backport awaits runtime. secd sandbox/keybag initialization unresolved. No Monterey desktop/input/app acceptance. Sleep/resume unsupported.]';break
 q.write_text('\n'.join(lines)+'\n')
print('Recorded AppleKeyStore/SATA runtime and genuine securityd PID failure')
