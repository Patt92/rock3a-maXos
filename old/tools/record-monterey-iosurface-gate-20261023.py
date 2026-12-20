#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,re,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
j=w/'logs/monterey-stackshot-session-20261023-j-serial.raw'
k=w/'logs/monterey-iosurface-session-20261023-k-serial.raw'
js=j.read_bytes().decode('utf-8','replace').replace('\r','')
ks=k.read_bytes().decode('utf-8','replace').replace('\r','')
assert 'RAVYN_STACKSHOT_SESSION_END' in js
assert 'STACKSHOT pid=143 ret=0 errno=0 bytes=5088' in js
assert 'USERSTACK tid=475' in js
assert 'IOSurfaceRoot  <class IOSurfaceRoot' in ks
assert 'IOSurfaceCreate=0x0' in ks
assert 'limits requested=24 ret=0x00000000 returned=24' in ks
for p in (j,k): shutil.copy2(p,r/'logs'/p.name)
report={'status':'GATE IDENTIFIED; correct-version kernel API backport pending',
 'native_stackshot':{'pid':143,'threads':9,'syscall':491,'result':0,'cache_slide':'0xbc13000','main_thread':475,
 'main_wait':'IOSurface __iosConnectInitalize, polling for absent IOSurfaceRoot',
 'caller':'CoreDisplay::CreateMetalDevice -> Metal MTLCopyDeviceForRegistryID -> IOSurface initialization'},
 'catalina_surface_test':{'version':'269.11','root_attached':True,'open':0,'limits24':0,'surface_create':None,'accepted':False,
 'windowserver_first_pid':152,'windowserver_first_exit_signal':11,'first_fault_pc':'0x7ff81a3a95d4','cache_slide':'0x12ef1000',
 'first_fault_unslid':'0x7ff8074b85d4','phase':'QuartzCore, exact first cause unresolved'},
 'monterey_surface':{'version':'302.15','fat_sha256':'a33082dad1dfea59d6a2c18c92292441d8a15f609f949a89110bacc49162a852','thin_sha256':'fab72eeac8aa8ba0e205b8639b9f18e7cf905c1fea650fd8b0e4794c786b6481','native_boot':'NOT RUN; 11 unresolved symbols'},
 'unresolved':['IOMallocZeroData','OSMetaClass six-argument zone constructor','IOUserClient OSSharedPtr output overload','IOMemoryDescriptor::getDMAMapLength','IOMemoryDescriptor::getDescriptorID','IOMemoryDescriptor::ktraceEmitPhysicalSegments','OSSet OSSharedPtr overload','IORegistryEntry::propertyExists','kern_os_zfree','task_id_token_port_name_to_task','zalloc_flags'],
 'read_only_static_evidence':['ev_6985746ab525d9574806a73dd9c7af33d6c32a8d1f8fed57e0ac0aaf762437ac','ev_240ad145fb5cccc1a061e85d3d451f6a6fb84d608781ebb8c86c17152a86a964','ev_cc43a9fa91967171ed55c4de21800f37372fb08d14f7bef6527ffe0442d16c87'],
 'serial_collector':'attach-monterey-serial-queue-20261023.py; Windows session 27893; K stays running for local serial diagnostics',
 'command_queue':str(w/'build/monterey-iosurface-session-20261023-k-commands.json')}
text=json.dumps(report,indent=2)+'\n'
for base in (r,w): (base/'logs/monterey-iosurface-gate-20261023.json').write_text(text)
heading='### 2026-10-23 — Native live stacks identify missing IOSurface; exact Monterey driver needs eleven kernel providers'
notes=r/'NOTES.md'
if heading not in notes.read_text():
 notes.write_text(notes.read_text()+'''\n\n'''+heading+'''

A new native diagnostic uses existing syscall 491 with the exact Darwin 19 stackshot config/KCDATA layout, bypassing sample's task-port limitation without weakening access checks. J captures the observer shell (1,696 bytes), WindowServer PID 143 (5,088 bytes, nine threads), and loginwindow PID 238 (1,760 bytes), all return 0. The WindowServer main thread 475 stops in IOSurface's __iosConnectInitalize under Metal MTLCopyDeviceForRegistryID and CoreDisplay::CreateMetalDevice. Exact REA assembly at unslid 0x7ff808cb194e is the return from sleep(1) inside the IOSurfaceRoot service lookup loop. The prior Monterey prelink recipe contains no IOSurface driver. This is a concrete missing-service gate after verified CoreDisplay 1/1 initialization.

Added the preserved genuine Catalina IOSurface 269.11 to an isolated cache with the same kernel/graphics bytes. K boots and registers IOSurfaceRoot; its genuine user client opens, and selector 13 accepts exactly the 24-byte limits buffer. However the genuine Monterey framework's surface creation returns NULL in a native allocation/write/share test. This fallback is not accepted. WindowServer does progress beyond the former wait, then its first PID 152 faults fetching an instruction in QuartzCore (runtime PC 0x7ff81a3a95d4, slide 0x12ef1000). The first cause is unresolved; later instances again meet the known stale framebuffer-owner defect. K now has a local root serial shell on the existing named pipe; the repaired host queue client normalizes double CRs and has executed bounded, verified command uploads. This avoids rebooting for every diagnostic command. The shell is only in this disposable VM.

Read-only extraction from the preserved G HFS root yields the actual Monterey IOSurface 302.15 binary. The exact x86_64 slice (offset 4096, 292,320 bytes) has SHA256 fab72eeac8aa8ba0e205b8639b9f18e7cf905c1fea650fd8b0e4794c786b6481 and is byte-identical to its part of the 703,120-byte universal file. The first direct universal-file prelink failed because the raw plktool input path expects a thin image; that attempt is preserved. The thin image has a real _kmod_info and now exposes exactly eleven unresolved providers: IOMallocZeroData; six-argument OSMetaClass zone constructor; IOUserClient's OSSharedPtr output overload; IOMemoryDescriptor getDMAMapLength/getDescriptorID/ktraceEmitPhysicalSegments; OSSet's OSSharedPtr overload; IORegistryEntry propertyExists; kern_os_zfree; task_id_token_port_name_to_task; and zalloc_flags. No native boot used the failed matching-driver cache.

Next implement the missing providers from the pinned local XNU 8020.140.41 reference, preserving public/vtable layouts and real allocation/refcount/MAC semantics. Task identities must use an actual typed IPC object and stable proc identity, with no-senders cleanup and native lifetime/permission tests; returning the current task for an arbitrary token is not acceptable. Then link/boot the actual 302.15 driver and repeat native surface allocation/write/Mach-port-sharing and WindowServer/loginwindow tests. Preserve and separately integrate the existing framebuffer close-work repair before accepting crash recovery. Monterey desktop/apps, repeated boot and packaging remain incomplete. The goal stays active.

Reports: logs/monterey-iosurface-gate-20261023.json, logs/monterey-iosurface-extraction-20261023.json, logs/monterey-iosurface-inputs-20261023.json, logs/monterey-iosurface-native-prelink-20261023.json. Source/builds: tools/stackshot-read.c, tools/iosurface-native-probe.c, tools/iosurface-protocol-probe.c. J is stopped and passes qemu-img check; preserved Catalina/U and disposable K remain running. K serial collector is Windows tool session 27893; its command queue is build/monterey-iosurface-session-20261023-k-commands.json. No subagents were used after the user's prohibition.
''')
plan=r/'PLAN.md';s=plan.read_text();a=s.index('## Phase 3 —');b=s.index('\n',a)
s=s[:a]+'''## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor interaction verified. Clean Monterey I verifies CoreDisplay 1/1 initialization and stable WindowServer/loginwindow processes; inherited /tmp/.CoreDisplayIOFBOpenInfo caused an abort/retry loop. Native J stackshots now pinpoint the next gate: IOSurface initialization polls for the missing IOSurfaceRoot driver. A Catalina 269.11 fallback registers that service but fails native Monterey surface creation and WindowServer faults later in QuartzCore; fallback is unaccepted. The actual Monterey IOSurface 302.15 is extracted and thinned without changing its x86_64 bytes. It needs eleven real Darwin 21 kernel-provider backports before linking. Current work is this driver/API compatibility, followed by native surface tests, session rendering, account authentication, input and downloaded GUI apps. Monterey desktop remains unverified.]'''+s[b:]
plan.write_text(s)
for p in (notes,plan): shutil.copy2(p,w/p.name)
print('Recorded native stackshot/IOSurface gate and next kernel providers.')
