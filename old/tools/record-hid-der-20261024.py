from pathlib import Path
import json,hashlib,re
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
serial=w/'logs/monterey-userfault-callers-20261024-w-serial.raw'
s=serial.read_text(errors='replace').replace('\r','')
sections={}
for name in ('hid_connection_read_w','der_probe_before_w'):
    a=s.rfind('RAVYN_CMD_BEGIN:'+name+'\n');b=s.find('RAVYN_CMD_END:'+name+' code=',a)
    assert a>=0 and b>a,name
    sections[name]=s[a:s.find('\n',b)+1]
assert 'flags=0x0 kr=0' in sections['hid_connection_read_w']
assert 'DER_PROBE header op=16 rc=-1 errno=22' in sections['der_probe_before_w']
report={'authority':'native VMware hardware-breakpoint capture and native csops/libxpc probe',
 'vm':'monterey-userfault-callers-20261024-w','serial_sha256':hashlib.sha256(serial.read_bytes()).hexdigest(),
 'sections':sections,'interpretation':'HID type-0 connection rejects absent admin capability. Received audit token equals native TASK_AUDIT_TOKEN. XML operation 7 returns the real signed entitlements including HID admin; operation 16 is unimplemented EINVAL, so unmodified Monterey libxpc returns NULL. Hardware watchpoint previously caught connection cleanup releasing parent event system, leaving SkyLight stale pointer. DER backport built; new X runtime not yet verified.',
 'source_reference':['https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/bsd/kern/kern_proc.c','https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/bsd/kern/ubc_subr.c']}
name='monterey-hid-der-entitlements-20261024.json'
for base in (r,w):(base/'logs'/name).write_text(json.dumps(report,indent=2)+'\n')
heading='### 2026-10-24 — HID lifetime fault traced to missing DER entitlement ABI; kernel backport built'
note='''

'''+heading+'''

W's checked user call frames resolve CFSetAddValue(NULL) to IOKit's IOHIDEventSystem service-notification set. A native Mach hardware data watchpoint catches the valid event-system object's +0x28 set being cleared by __IOHIDEventSystemRelease, called by IOHIDEventSystemConnectionReleasePrivate during failed connection creation. The genuine framework stores its parent pointer before the successful-path retain; cleanup therefore releases the parent when this connection fails. A follow-up hardware execution breakpoint at preferred 0x7ff802d520a5 captures client type0, flags0, no XPC entitlement dictionary, and a received audit token identical to TASK_AUDIT_TOKEN (PID18497/version48135). XML csops operation7 succeeds and includes com.apple.private.hid.client.admin=true. The new native baseline probe proves operation16 returns EINVAL, and genuine libxpc consequently returns NULL. Matching Monterey libxpc disassembly calls operation16 and _xpc_create_from_ce_der with no XML fallback. This resolves the immediate missing ABI behind HID connection failure; runtime causality after the backport remains to be verified.

Added CS_OPS_DER_ENTITLEMENTS_BLOB=16 to the existing csops path, retaining audit-token PID/version checks, MAC checks, process-validity checks and csops_copy_token range semantics. The getter reads the actual signature's DER slot7 and compares its hash with the selected signed CodeDirectory; malformed/duplicate DER slots are rejected at signature validation. Signature reconstitution retains XML and DER, including DER-only signatures. No cs_blob layout change, fabricated entitlement, signature bypass, AVX masking, Apple executable replacement, or running-data patch is used by this backport. Apple XNU8020.140.41 is the source reference. Legacy AMFI conversion of XML-only signatures to DER is not implemented by this patch; native DER-signed Monterey binaries are the present target.

Kernel build and prelink pass. Kernel cb226461b4b3740c3716d979786c2b171dfc60acd4a645de986077192ac41e0c; cache 3f12fa681f7b1f805d5b4488d4382a64961a923f58963a46c36cac7282b33adf. Reviewable patch patches/monterey-der-entitlements-20261024.patch; before-sources retained in build/monterey-der-entitlements-before-20261024. Baseline native probe fails as expected (operation16 EINVAL, XML valid, stale audit token ESRCH, libxpc NULL). W was synced, stopped and preserved as X's parent; original Catalina/U VMs untouched. X is prepared for isolated runtime verification on four vCPUs with AVX enabled. No Monterey desktop/input/app acceptance yet. Evidence logs/monterey-hid-der-entitlements-20261024.json and raw W serial; native diagnostic source/build hashes retained.
'''
for base in (r,w):
    p=base/'NOTES.md';text=p.read_text();assert heading not in text;p.write_text(text+note)
    p=base/'PLAN.md';text=p.read_text();lines=text.splitlines()
    for i,line in enumerate(lines):
        if line.startswith('## Phase 3 '):lines[i]='## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: IOSurface/task tokens and DSMOS pass; AVX enabled. HID use-after-release traced to missing DER csops operation16; backport built, isolated runtime verification pending. Separate software-display path remains under investigation. No Monterey desktop/app acceptance.]';break
    p.write_text('\n'.join(lines)+'\n')
print(name)
