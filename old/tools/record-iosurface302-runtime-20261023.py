from pathlib import Path
import difflib,hashlib,json,plistlib,re,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
src=r/'src/ravynos/Kernel/xnu'
prefix='monterey-iosurface302-portlock-20261023-m'
serial=w/'logs'/(prefix+'-serial.raw')
text=serial.read_text(errors='replace').replace('\r','')
assert text.count('IOSURFACE_NATIVE_PASS allocation_write_lock_unlock_and_Mach_port_sharing')==2
assert text.count('TASK_IDENTITY_NATIVE_PASS failures=0')==2
assert 'RAVYN-IOFB-CLOSE display-A owner_cleared=1' in text
assert 'TOKEN_CHECK read_cannot_write PASS code=0x4' in text
assert 'TOKEN_CHECK exited_identity_not_found PASS code=0x38' in text
report={'native':True,'os':'Monterey 12.7.6 / 21H1320','kernel':'source Darwin 19.6.0',
 'vm':'stock VMware Workstation, EFI other-64, 4 vCPUs, 4096 MiB, no unlocker',
 'surface_passes':2,'task_identity_passes':2,'task_identity_checks_per_run':len(re.findall('TOKEN_CHECK .* PASS',text))//2,
 'surface_operations':['allocation','CPU mapping/write','lock/unlock','Mach-port round trip and data comparison'],
 'framebuffer_close_owner_cleared':True,'WindowServer_first_pid':166,'WindowServer_replacement_pid':219,
 'display':'native gray graphical frame and cursor; no login UI or desktop accepted',
 'loginwindow_pid':265,'loginwindow_main_base':'0x1097cd000','dyld_base':'0x11701d000','shared_cache_slide':'0xdd73000',
 'next_gate':'Protected loginwindow TEXT page fault; native kernel stack blocks in apple_protect_pager_data_request. No DSMOS/SMC in this cache.',
 'task_token_limitations':['corpse identity tokens unsupported','INSPECT redemption returns KERN_NOT_SUPPORTED; no CONTROL substitution'],
 'artifacts':{}}
for p in [serial,w/'logs'/(prefix+'-vnc-current.bmp'),r/'logs/loginwindow-m-kernel-stack-20261023.json',r/'logs/monterey-iosurface302-kpis-portlock-20261023-prelink.json']:
 report['artifacts'][str(p)]={'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
for p in [serial,w/'logs'/(prefix+'-vnc-current.bmp')]:shutil.copy2(p,r/'logs'/p.name)

# Capture only this backport, relative to snapshots that already include prior
# project changes. New files and the later MAC/return-code edits are included.
originals={}
manifest=json.loads((r/'logs/iosurface302-kernel-backport-20261023.json').read_text())
before=Path(manifest['snapshot'])
for rel,info in manifest['changes'].items():
 originals[rel]=(before/rel).read_text() if info['before'] else ''
mac_before=r/'build/task-identity-mac-hook-20261023-before'
for rel in ['security/mac_policy_v80.h','security/mac_process.c','security/mac_framework.h']:
 originals[rel]=(mac_before/rel).read_text()
ret=src/'osfmk/mach/kern_return.h'
originals['osfmk/mach/kern_return.h']=ret.read_text().replace('/* XNU 8020 task identity protocol return values. */\n#define KERN_DENIED 53\n#define KERN_NOT_FOUND 56\n\n','')
patch=[]
for rel,old in sorted(originals.items()):
 p=src/rel;new=p.read_text().rstrip()+'\n';p.write_text(new)
 patch.extend(difflib.unified_diff(old.splitlines(True),new.splitlines(True),
    fromfile='a/Kernel/xnu/'+rel,tofile='b/Kernel/xnu/'+rel))
path=r/'patches/monterey-iosurface302-kernel-kpis-20261023.patch'
path.write_text(''.join(patch));shutil.copy2(path,w/'patches'/path.name)
gfx=r/'src/ravynos/Kernel/Extensions/IOGraphics/IOGraphicsFamily/IOFramebuffer.cpp'
gfx_old=before/'IOGraphics/IOFramebuffer.cpp'
gfpatch=r/'patches/monterey-framebuffer-close-20261023.patch'
rel='Kernel/Extensions/IOGraphics/IOGraphicsFamily/IOFramebuffer.cpp'
gfpatch.write_text(''.join(difflib.unified_diff(gfx_old.read_text().splitlines(True),gfx.read_text().splitlines(True),fromfile='a/'+rel,tofile='b/'+rel)))
shutil.copy2(gfpatch,w/'patches'/gfpatch.name)
report['source_patch_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()

# Correct metadata to hash CFBundleExecutable, not a retained universal backup.
smc_report=r/'logs/monterey-iosurface302-smc-20261023-prelink.json'
smc=json.loads(smc_report.read_text())
for entry in smc['smc_inputs']:
 bundle=Path(entry['path']);info=plistlib.loads((bundle/'Contents/Info.plist').read_bytes())
 entry['binary_sha256']=hashlib.sha256((bundle/'Contents/MacOS'/info['CFBundleExecutable']).read_bytes()).hexdigest()
for base in (r,w):
 (base/'logs'/smc_report.name).write_text(json.dumps(smc,indent=2)+'\n')
 (base/'logs'/(prefix+'-runtime.json')).write_text(json.dumps(report,indent=2)+'\n')

heading='### 2026-10-23 — IOSurface 302.15 and real task tokens pass natively; Monterey draws gray frame/cursor'
notes=r/'NOTES.md';old=notes.read_text();assert heading not in old
entry='''

'''+heading+'''

Backported the eleven actual providers needed by unmodified Monterey IOSurface 302.15. The pinned Apple XNU 8020 reference supplies real OSSharedPtr ownership, a named 64-bit zone flags ABI and metaclass zone constructor, zero/data allocations, memory-descriptor ID/DMA accounting and physical-segment tracing, and registry lookup. Task identity uses typed IKOT 50 IPC, stable BSD proc identity, retained/released objects, no-senders cleanup, the exact v80 MAC token-redemption slot 99 and distinct CONTROL/READ/NAME converters. Corpse tokens and INSPECT redemption remain explicitly unsupported. No arbitrary token becomes current_task and no READ capability becomes CONTROL.

The first L surface experiment stalled. A source audit found the new last-reference token path called ipc_kobject_set while already holding the port lock. Corrected it to ipc_kobject_set_atomically, rebuilt and linked. The initial installer also buffered early serial data until setup completed, losing the stalled experiment's useful tail; subsequent collectors persist each block immediately and normalize double CRs. L is preserved, stopped, and qemu-img check passes; do not claim the missing serial tail proves its precise runtime call chain.

Fresh M boots the corrected kernel 5717decd3603c4a4231ba5b14b7416a58a323fcc829de8629553e7e69301329b and untouched IOSurface x86 slice fab72eeac8aa8ba0e205b8639b9f18e7cf905c1fea650fd8b0e4794c786b6481. In BOTH single-user and multiuser mode the genuine Monterey framework allocates a 64x64/16384-byte surface, maps and writes memory, locks/unlocks, makes a Mach port, looks up the surface again and verifies bytes. Both native task-token runs pass every check, including read-only VM access, rejected writes, rejected wrong kobject and invalid flavor, 512 create/no-senders cycles, a live child identity and KERN_NOT_FOUND after child exit. These cycles exercise cleanup but do not independently measure a long-term leak rate.

Integrated the earlier verified framebuffer close-work handshake into the current trace-enabled graphics source, preserving the current user-client instrumentation. Native evidence now records first WindowServer PID166 SIGSEGV, then RAVYN-IOFB-CLOSE owner_cleared=1, then replacement PID219 running and owning IOSurfaceRootUserClient. CoreDisplay records 2 successful opens, 0 failures and 1/1 initialized. VNC now shows a gray graphical frame with an arrow cursor, not the prior kernel-console screen. No keyboard/pointer motion, login UI, desktop or downloaded Monterey GUI app is accepted yet.

Precise next gate: loginwindow PID265 is uninterruptibly blocked in strlen during Objective-C image mapping. READ-only task metadata and independent CONTROL register observation agree on main base 0x1097cd000, dyld base 0x11701d000 and cache slide 0xdd73000. Native KCDATA kernel LR frames resolve to apple_protect_pager_data_request -> memory_object_data_request -> vm_fault_page -> user_trap. The exact unmodified loginwindow __TEXT has PROTECTED_VERSION_1, the serial log says Waiting for DSMOS, and this Monterey prelink recipe omitted the complete SMC/DSMOS path. Prepared a fresh N with the same kernel/IOSurface/graphics plus genuine AppleSMC3.1.9, DSMOS7.0.0/watchdog and pinned Lilu1.7.2/VirtualSMC1.3.8, using the established platform personality adaptation and existing documented boot flags. Its prelink passes; native N result is pending.

Validation limits: the kernel and prelink build succeed, current native capability tests pass, and established task/map converters remain unchanged. The old check-task-read-boundaries helper still fails its historical task-field/full-MAC-source-equality guards because it predates the prior task/MAC backports; do not report that helper as green. Its whitespace complaints are corrected in the scoped source patch. Full packaging/replay, durable boot and crash recovery, the initial WindowServer QuartzCore fault, full Monterey desktop/app interaction and the dead-last alternate DE remain open.

Evidence: logs/monterey-iosurface302-portlock-20261023-m-runtime.json; full serial and VNC artifacts; logs/loginwindow-m-kernel-stack-20261023.json; logs/monterey-iosurface302-smc-20261023-prelink.json. Final scoped kernel and framebuffer patches are in patches/. M was synced and stopped before the isolated N boot. Preserved Catalina and Monterey U remain untouched. No subagents used. Goal active.
'''
notes.write_text(old+entry)
plan=r/'PLAN.md';lines=plan.read_text().splitlines()
for i,line in enumerate(lines):
 if line.startswith('## Phase 3 —'):
  lines[i]='## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey M: genuine IOSurface 302.15 allocation/write/Mach-port sharing and task-token native tests pass twice; framebuffer close recovery verified; WindowServer renders gray frame/cursor. loginwindow is blocked in the protected-page pager; isolated N restores the proven SMC/DSMOS path. No Monterey login UI or full desktop accepted.]'
plan.write_text('\n'.join(lines)+'\n')
for p in (notes,plan):shutil.copy2(p,w/p.name)
print(json.dumps({'runtime_report':str(r/'logs'/(prefix+'-runtime.json')),'kernel_patch_sha256':report['source_patch_sha256'],'surface_passes':2,'token_passes':2,'next':'SMC/DSMOS runtime in N'},indent=2))
