from pathlib import Path
import hashlib,json,re,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
name='monterey-userfault-trace-20261023-v';p=w/'logs'/(name+'-serial.raw');t=p.read_text(errors='replace')
report={'profile':name,'accepted_cpu_policy':'AVX and AVX2 enabled','desktop_accepted':False,'files':{},'first_faults':[],'debug_test':[],'rejected_signing':[]}
for line in t.splitlines():
 if line.startswith('RAVYN-USER-FAULT '):report['first_faults'].append(line)
 if line.startswith(('CD_MODE_DEBUG ','DEBUG_WS_PID=','START_SUSPENDED=','MODE_DEBUG_EXIT=')):report['debug_test'].append(line)
 if any(x in line for x in ['Unsatisfied Entitlements:','Code has restricted entitlements,','signature validation failed fatally:']):report['rejected_signing'].append(line)
for p in (w/'logs').glob(name+'*'):
 if p.is_file():shutil.copy2(p,r/'logs'/p.name);report['files'][p.name]={'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
assert any('old=0 new=1' in line for line in report['debug_test'])
assert any('pid=1477 ' in line and 'addr=0x0 ' in line for line in report['first_faults'])
note='''

### 2026-10-24 — Initial fault captured; CoreDisplay mode is independent of SkyLight; CFSet NULL remains

V boots the opt-in user-fault tracing kernel with AVX/AVX2 enabled and DSMOS startup explicitly captured. Both genuine surface and task-token probes pass twice. Crucially, recording failed vm_fault BEFORE exception dispatch exposes the real fault: first WindowServer PID171 gets KERN_INVALID_ADDRESS (1), addr=0x10, preferred PC 0x7ff80176be03 (CoreDisplay hardware-display enumeration). Several replacements fault at addr=0 and preferred PC 0x7ff8003adcbf, resolved by the pinned cache to CoreFoundation CFSetAddValue+18. The older all-thread exit-register dump is not a reliable way to select the first fault. The former emphasis on LINKEDIT reads/dyld symbol lookup was misleading; those cache reads are not the demonstrated initial failure. Neither a missing permanent cache mapping nor AVX instruction execution explains this NULL pointer evidence.

V's native launchd argument readback confirms the genuine WindowServer has -daemon and -x while kern.safeboot=0. That changes SkyLight's safe state but does not initialize CoreDisplay's separate gServerRunningInSafeMode. Thus the earlier statement that process -x alone bypassed the virtual-display fault was an unproven inference and is superseded by this first-fault trace.

Tested a source-built library that invokes CoreDisplay's actual CGXSetServerRunningInSafeMode API, inserted only through this job's DYLD_INSERT_LIBRARIES. Launchd readback shows the variable but neither of two constructors runs (the second has an unconditional entry marker). This path is not accepted. A separately built startup launcher reproduces the original main's UID/GID88 and named com.apple.WindowServer sandbox setup, then calls the real API and unchanged SLXServer. Native output verifies the credential changes, sandbox initialization, selected CoreDisplay mode and AVX/AVX2=1, but it exits 1 before framebuffer initialization. The source IOHIDUserClient requires the WindowServer server-access entitlement; absence of those capabilities is a concrete launcher defect, though the exact runtime exit cause was not separately logged.

An ad hoc variant carrying the original 37 declared WindowServer entitlements (under org.ravynos.WindowServer.SoftwareDisplay, without an Apple certificate) is explicitly REJECTED by genuine AMFI: restricted entitlements and failed signature validation. This is an unsuccessful experiment, not a working trusted service. No global entitlement, sandbox or signature bypass was added. Restored the original Apple WindowServer job/executable and removed DYLD insertion before preserving V as a stopped parent. Rejected artifacts and source are retained with hashes in logs/software-windowserver-launcher-entitled-20261024.json.

To isolate the mode boundary while retaining the real signed executable, launchctl debug --start-suspended and kickstart -p start the genuine WindowServer as PID1477. A narrow native CONTROL diagnostic verifies the exact executable path, matching x86_64h shared-cache UUID, all 13 bytes of the actual mode setter, and an empty virtual-display list. With a genuine task_suspend2 send-once suspension token it changes ONLY the mode byte from 0 to1, reads it back, resumes and sends SIGCONT. This is a documented per-process runtime DATA diagnostic, not a replacement GPU, a READ-to-CONTROL conversion, an AVX change or a claim of an unmodified running data segment. Dropping the token releases its hold if the helper exits. API setter bytes/address and the cache UUID are pinned in tools/coredisplay-mode-debug.c.

The controlled mode change succeeds, but PID1477 then faults at CFSetAddValue+18 with NULL set, without the earlier 0x10 virtual-display failure. No desktop appears. This identifies a second concrete initialization defect rather than establishing a usable software desktop. Native helper SHA9179e5893c2892e30dc3462fb87073848410fa2e66d2afd463e7e49677c6a5f2; build/source reports are preserved. The helper is diagnostic only; this does not establish an acceptable persistent boot policy.

Added opt-in checked user-frame capture to the kernel's failed-fault trace: first arguments and up to16 monotonically increasing, aligned user frames read through copyin, with bounds/error checks. W uses kernel d51501844298e70f8290646c8beae4c7812ac328422ddfd4bcbb92b727e5b537 and cache 1b77ce16163b73d70faa799df0a74016adacc2d88c74d6d5efa1e3eefb5e9f00. It is a fresh COW child of stopped/synced V, with a minimal setup reusing hash-checked native diagnostics already in that parent. Its genuine surface/task probes repeat in single-user and multiuser; current first-fault caller capture is pending. The factory now accepts an explicit --parent-profile; reports' source_vm/root_parent fields, rather than the old generic experiment prose, identify W's actual V parent.

V passes qemu-img check. Preserved Catalina/U remain untouched. CPU sources remain at their verified pre-SSE2 hashes. Monterey desktop/input/app acceptance, permanent software-display integration, packaging and the final alternate desktop remain incomplete. No subagents used. Goal active.
'''
notes=r/'NOTES.md';assert '### 2026-10-24 — Initial fault captured;' not in notes.read_text();notes.write_text(notes.read_text()+note);shutil.copy2(notes,w/'NOTES.md')
plan=r/'PLAN.md';text=plan.read_text();text,count=re.subn(r'^## Phase 3 .*$', '## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: native IOSurface/task tokens and DSMOS startup pass; AVX retained. First-fault tracing identifies CoreDisplay virtual-display NULL and a separate CFSetAddValue(NULL). Pinned mode diagnostic bypasses the former, not the latter. No Monterey desktop/app acceptance.]',text,count=1,flags=re.M);assert count==1;plan.write_text(text);shutil.copy2(plan,w/'PLAN.md')
for base in [r,w]:(base/'logs/monterey-first-fault-mode-debug-20261024.json').write_text(json.dumps(report,indent=2)+'\n')
shutil.copy2(w/'tools/record-userfault-debug-20261024.py',r/'tools/record-userfault-debug-20261024.py')
print(json.dumps({'faults':len(report['first_faults']),'debug':report['debug_test'],'files':len(report['files'])},indent=2))
