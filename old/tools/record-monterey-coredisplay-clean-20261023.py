#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,re,subprocess
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
n='monterey-coredisplay-clean-state-20261023-i'
raw=w/'logs'/(n+'-serial.raw')
s=raw.read_bytes().decode('utf-8','replace').replace('\r','')
t=s[s.index('RAVYN_COREDISPLAY_CLEAN_BEGIN'):]
assert 'RAVYN_COREDISPLAY_CLEAN_END' in t
history=re.findall(r'--(?:framebuffer-history|history-after-loginwindow)--\s*([0-9\s]+)',t)
values=[list(map(int,x.split())) for x in history]
assert len(values)==2 and all(x==[1,140,1,0,1,1] for x in values),values
assert not re.findall(r'RAVYN-EXIT pid=\d+ name=WindowServer ',s)
jobs=[]
for name,body in re.findall(r'system/com.apple.(WindowServer|loginwindow) = \{(.*?)\n\}',t,re.S):
    fields={key: re.search(r'^\s*'+re.escape(key)+r' = (.*)$',body,re.M).group(1) for key in ('state','runs','pid','last exit code')}
    jobs.append({'job':name,**fields})
assert all(x['state']=='running' and x['runs']=='1' and x['last exit code']=='(never exited)' for x in jobs)
early=w/'logs'/(n+'-vnc-early.bmp'); final=w/'logs'/(n+'-vnc-final.bmp')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(early)==sha(final)
vmrun='/mnt/c/Program Files/VMware/VMware Workstation/vmrun.exe'
running=subprocess.check_output([vmrun,'-T','ws','list'],text=True)
assert n+'.vmx' not in running
disk=w/'vmware/monterey-actual-root-cachepath'/('monterey-root-'+n+'.vmdk')
check=subprocess.check_output(['qemu-img','check',str(disk)],text=True).strip()
report={'status':'NATIVE INITIALIZATION PASS; desktop still absent','name':n,'capture_seconds':240,
        'experiment':'Rename only inherited /tmp/.CoreDisplayIOFBOpenInfo before native normal startup, preserving the file under cores. Same kernel, KEXTs and userspace as G.',
        'history_before':{'installer':1,'first_pid':136,'successes':2,'failures':9,'expected':1,'initialized':0},
        'history_before_and_after_loginwindow':values,'jobs':jobs,'windowserver_exits':0,
        'loginwindow_kickstart_exit':0,'vnc_observation':'Darwin kernel-console text, no login UI or desktop',
        'early_vnc_sha256':sha(early),'final_vnc_sha256':sha(final),'serial_sha256':sha(raw),
        'root_cow_check':check,'running_vms_after_stop':running,'stock_vmware':True,'unlocker_used':False,
        'static_evidence_ids':['ev_c5f842987613bddae0f7ecf6e588b667f15bf696e126c1bf01dd4b7ea27acec7','ev_a19410ef7b4afa4b0f484cbf47699f34d58200a2dbd2ca71c1f591cb8e602248','ev_4aa55814c42cd5c5ee67c33184dbf79f8ddeb65eda00a9b7b3d30f2d8568a2f6'],
        'CoreDisplay_sha256':'3d8adfaab39d129cae261caa191a180c8dae9dff8774ebfe2ff3c515a8b1bb97'}
payload=json.dumps(report,indent=2)+'\n'
for base in (r,w): (base/'logs'/(n+'-runtime.json')).write_text(payload)
shutil_import=__import__('shutil')
shutil_import.copy2(raw,r/'logs'/raw.name)
heading='### 2026-10-23 — CoreDisplay temporary history explains the successful-open abort; clean initialization verified'
notes=r/'NOTES.md'
assert heading not in notes.read_text()
addition='''

'''+heading+'''

Exact CoreDisplay decompilation and assembly show that MappedDisplay.cpp:5464 compares the previous expected/initialized framebuffer result from /tmp/.CoreDisplayIOFBOpenInfo against this attempt. A transition between failure and success triggers its diagnostic assertion after writing the new result. This is separate from a failed IOServiceOpen. The G COW stored 2 successes, 9 failures and 0/1 initialized; H stored 3 successes, 18 failures and 0/1 after the first successful initialization aborted and later opens failed ExclusiveAccess. The first H run's post-cursor-map display-mode query is also beyond the successful mach_make_memory_entry_64 branch.

A fresh child I of G preserved the inherited 24-byte file under cores and removed it before exiting single-user mode. Kernel, KEXTs, userspace and framebuffer calls were unchanged. Native CoreDisplay now records first PID 140, 1 successful initialization, 0 failures and 1/1 framebuffers initialized. WindowServer stayed on PID 140, runs=1, never exited through the complete 240-second capture. After kickstarting loginwindow (exit 0), loginwindow PID 235 also ran with runs=1 and no exit. The two observer snapshots preserve the same 1/1 result. This verifies the history reset removes this abort/retry loop; it does not yet establish correct general boot-time /tmp cleanup.

The VNC images remain identical Darwin console text (SHA256 d223dc81410ebb0eab6452b02af3cda44810f5cc75a64a6d4ee5d47b3699cd2e). IOConsoleUsers is empty. The remaining GUI gate is after successful display initialization, while WindowServer and loginwindow are live. Next collect their native read-only kernel stackshots rather than relying on sample's unavailable task-inspection capabilities. The framebuffer close-work defect still requires integration and recovery testing; it was not changed for I.

Read-only HFS extraction also corrects the account interpretation: H did create a partial ravynlab UID 501/GID 20 record despite launchctl EIO messages. Its plist lacks authentication_authority and ShadowHashData; authentication and a valid home were never verified. G has no ravynlab record. Do not reuse H as an authenticated account or interpret stderr alone as proof that no mutation occurred.

I was stopped after capture and its COW passes qemu-img check. The preserved Catalina and Monterey U VMs remain running. Report: logs/monterey-coredisplay-clean-state-20261023-i-runtime.json. Exact CoreDisplay pseudocode/assembly, G/H read-only filesystem reports, scripts, serial and VNC evidence are preserved in both workspaces. Monterey desktop, downloaded GUI app, repeatable normal boot, delivery and the last-priority alternate desktop remain incomplete.
'''
notes.write_text(notes.read_text()+addition)
plan=r/'PLAN.md'
text=plan.read_text()
start=text.index('## Phase 3 —')
end=text.index('\n',start)
text=text[:start]+'''## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor interaction verified. Clean-state Monterey candidate I now verifies 1/1 CoreDisplay framebuffers initialized, 1 successful attempt, 0 failures, and WindowServer PID 140/runs=1/no exit during a 240-second capture. An inherited /tmp/.CoreDisplayIOFBOpenInfo result caused the successful-open abort/retry loop; preserving/removing it before normal startup fixes that run. loginwindow starts as PID 235/runs=1/no exit, but VNC remains kernel-console text and IOConsoleUsers is empty. Current gate: live WindowServer/loginwindow initialization and session presentation. H has a partial UID 501 record without verified authentication; G/I have no lab account. Monterey desktop, input and downloaded GUI-app interaction remain unverified.]'''+text[end:]
plan.write_text(text)
for file in ('NOTES.md','PLAN.md'): shutil_import.copy2(r/file,w/file)
print(payload)
