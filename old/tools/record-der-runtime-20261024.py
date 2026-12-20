from pathlib import Path
import json,hashlib
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=w/'logs/monterey-der-entitlements-20261024-x-serial.raw';s=p.read_text(errors='replace').replace('\r','')
ids=['der_bool_repeat_and_services_x','native_desktop_stacks_x','loginwindow_logs_read_x','windowserver_construct_capture_x','freeze_x_for_render_child']
sections={}
for name in ids:
 a=s.rfind('RAVYN_CMD_BEGIN:'+name+'\n');b=s.find('RAVYN_CMD_END:'+name+' code=',a);assert a>=0 and b>a,name
 sections[name]=s[a:s.find('\n',b)+1]
assert 'hid_admin=1 der_bytes=1725' in sections[ids[0]] and 'DER_PROBE result=PASS' in sections[ids[0]]
assert 'WS_CONSTRUCT_RESULT eax=46' in sections[ids[3]]
assert 'name=WindowServer signal=' not in s and 'RAVYN-USER-FAULT pid=146' not in s
report={'vm':'monterey-der-entitlements-20261024-x','serial_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
 'kernel_sha256':'cb226461b4b3740c3716d979786c2b171dfc60acd4a645de986077192ac41e0c','cache_sha256':'3f12fa681f7b1f805d5b4488d4382a64961a923f58963a46c36cac7282b33adf',
 'genuine_windowserver':{'pid':146,'runs':1,'exited':False,'main_stack':'CGXRunOneServicesPass / server_loop / SLXServer','process_arguments':['-daemon','-x'],'runtime_data_patches':False,'avx1':1,'avx2':1},
 'native_der':'XML2604 bytes; DER1725 bytes magic fade7172; stale token ESRCH; short buffer ERANGE; genuine libxpc HID admin true. Corrected C bool ABI helper repeated PASS.',
 'host_hash_validation':'9 checks pass with ASan/UBSan; exact getter and lookup functions, not full kernel execution',
 'next_blocker':'loginwindow exits0 after SLSNewConnection failure. Hardware execution breakpoint in genuine WS sees mach_port_construct(flags0x293) return KERN_NOT_SUPPORTED46; source explicitly rejects MPO_TG_BLOCK_TRACKING. Separate invalid-memory reply log has not yet been linked causally.',
 'acceptance':'VNC kernel-console text; no Monterey desktop/input/app acceptance','sections':sections}
for base in (r,w):(base/'logs/monterey-der-entitlements-runtime-20261024-x.json').write_text(json.dumps(report,indent=2)+'\n')
heading='### 2026-10-24 — DER ABI verified natively; WindowServer reaches service loop; render-port gate isolated'
note='\n\n'+heading+'''

X boots the DER kernel on four vCPUs with AVX1/AVX2=1 and kern.safeboot0. Genuine WindowServer PID146 remains on runs1 without exit throughout the capture; no previous CFSet(NULL) or virtual-display user faults occur. Native stackshot resolves its main stack to CGXRunOneServicesPass/server_loop/SLXServer. The actual Apple executable/job remains active with process -daemon -x; no diagnostic BSS rewrite or injected library is applied in X. Native DER returns the genuine 1725-byte blob (fade7172), XML remains2604 bytes, short buffers ERANGE, stale audit identity ESRCH, and genuine libxpc reads HID admin=true. A corrected bool-signature helper repeats PASS. Exact kernel getter/hash lookup host tests pass nine cases under ASan/UBSan, including tampered data and missing/nonmatching signed slot; that host scope does not cover full signature parser/reconstitution. Surface and task-token native tests repeat successfully. Unified log show now returns real service diagnostics.

Loginwindow exits0 after creating security session257: SLSNewConnection cannot get connection port, mainConnectionID0, CGSSetLoginwindowConnection1002. Root native SkyLight connection probe gets CGError1000. A native execution breakpoint at genuine WindowServer's mach_port_construct return (preferred7ff8055d2c45) captures EAX46/KERN_NOT_SUPPORTED. Exact requested flags0x293 include MPO_TG_BLOCK_TRACKING, which the current kernel explicitly rejects. This is an independent next gate. WindowServer also logs CGXPostReplyMessage invalid memory; no causal claim for that message is made yet.

Added an Intel-scoped render-port backport: authorize TASK_GRAPHICS_SERVER role, validate a real IKOT_WORK_INTERVAL whose type is CA_RENDER_SERVER using retained native object lookup, preserve guarding/queue/send-right rules and mutually exclusive label validation, and record its classification in appended private port state. Matching Monterey Intel builds compile thread-group performance callbacks out; this patch follows that configured Intel behavior and does not claim ARM thread-group performance support. ARM/CONFIG_THREAD_GROUPS remains explicitly unsupported for this port option. No arbitrary work-interval port or unconditional-success flag is accepted. The ad hoc native probe cannot create privileged intervals; the genuine WindowServer will supply the positive path. Source snapshot and patches/monterey-render-server-ports-20261024.patch retained; kernel build/prelink pass. Kernel dfe5cc5ffeb2f25efb5742da4825d39bda30440505604791172e529060711abd; cache ff5783fca9adbc1b7fbbfbc3a68444406941200eb5413ae236715cadbe056f87. New Y runtime pending.

X was synced/stopped and passes the factory's qemu-img parent check. Catalina/U preserved. Runtime evidence logs/monterey-der-entitlements-runtime-20261024-x.json; exact W/X serial logs and VNC initial image retained. No Monterey desktop/input/downloaded app acceptance yet; goal remains active.
'''
for base in (r,w):
 p=base/'NOTES.md';text=p.read_text();assert heading not in text;p.write_text(text+note)
 p=base/'PLAN.md';lines=p.read_text().splitlines()
 for i,line in enumerate(lines):
  if line.startswith('## Phase 3 '):lines[i]='## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: DER entitlement ABI fixed and verified; genuine WindowServer runs its service loop, AVX enabled. Loginwindow cannot connect because render-server Mach-port option returns NotSupported; Intel backport built, Y runtime pending. No Monterey desktop/app acceptance.]';break
 p.write_text('\n'.join(lines)+'\n')
print('recorded verified DER runtime and render-port gate')
