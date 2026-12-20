#!/usr/bin/env python3
"""Stage the reference x86_64 shared-region window and bounded syscall diagnostics."""
from pathlib import Path
import hashlib,json,re,subprocess
root=Path('/mnt/build/ravynOS');src=root/'src/ravynos/Kernel/xnu'
work=root/'build/monterey-shared-window';work.mkdir(exist_ok=True)
header=src/'osfmk/mach/shared_region.h';unix=src/'bsd/vm/vm_unix.c'
reference=root/'src/apple-xnu-8020.140.41-reference/osfmk/mach/shared_region.h'
if (work/'shared_region.before.h').exists() or (work/'vm_unix.before.c').exists():raise SystemExit('refusing to replace the pre-edit source checkpoint')
sha=lambda data:hashlib.sha256(data).hexdigest()
before_h=header.read_text();before_c=unix.read_text();ref=reference.read_text()
names=['SHARED_REGION_BASE_X86_64','SHARED_REGION_SIZE_X86_64','SHARED_REGION_NESTING_BASE_X86_64','SHARED_REGION_NESTING_SIZE_X86_64']
old={};new={};after_h=before_h
for name in names:
    pattern=r'(?m)^(#define '+name+r'\s+)(0x[0-9A-Fa-f]+ULL)$'
    current=re.search(pattern,before_h);target=re.search(pattern,ref)
    if not current or not target:raise SystemExit('missing exact shared-region constant '+name)
    old[name]=current.group(2);new[name]=target.group(2)
    after_h,count=re.subn(pattern,lambda match:match.group(1)+target.group(2),after_h)
    if count!=1:raise SystemExit('ambiguous shared-region constant '+name)
start=before_c.index('int\nshared_region_map_and_slide_2_np(')
end=before_c.index('\n\treturn error;\n}\n',start)+len('\n\treturn error;\n}\n')
body=before_c[start:end]
def replace_once(old_text,new_text):
    global body
    if body.count(old_text)!=1:raise SystemExit('unexpected syscall source checkpoint: '+old_text[:60])
    body=body.replace(old_text,new_text,1)
replace_once('\tboolean_t mappings_installed = FALSE;', '\tboolean_t mappings_installed = FALSE;\n\tboolean_t inputs_copied = FALSE;')
replace_once('\n\tif (files_count == 0 || mappings_count == 0) {', '\n\tSHARED_REGION_TRACE_INFO(("shared_region: syscall536 pid=%d files=%u mappings=%u enter\\n",\n\t    p->p_pid, files_count, mappings_count));\n\n\tif (files_count == 0 || mappings_count == 0) {')
replace_once('\n\t/* Every file contributes a contiguous range; require an exact partition. */', '\n\tinputs_copied = TRUE;\n\n\t/* Every file contributes a contiguous range; require an exact partition. */')
replace_once('\ndone:\n', '\ndone:\n\tSHARED_REGION_TRACE_INFO(("shared_region: syscall536 pid=%d files=%u mappings=%u first=0x%llx slide=0x%x chroot=%d errno=%d kr=%d installed=%d\\n",\n\t    p->p_pid, files_count, mappings_count,\n\t    (unsigned long long)(inputs_copied ? mappings[0].sms_address : 0),\n\t    slide_amount, is_chrooted, error, kr, mappings_installed));\n')
after_c=before_c[:start]+body+before_c[end:]
(work/'shared_region.before.h').write_text(before_h);(work/'vm_unix.before.c').write_text(before_c)
header.write_text(after_h);unix.write_text(after_c)
patch=b''
for backup,path,label in ((work/'shared_region.before.h',header,'Kernel/xnu/osfmk/mach/shared_region.h'),(work/'vm_unix.before.c',unix,'Kernel/xnu/bsd/vm/vm_unix.c')):
    result=subprocess.run(['diff','-u','--label','a/'+label,'--label','b/'+label,str(backup),str(path)],capture_output=True)
    if result.returncode not in (0,1):raise SystemExit(result.stderr.decode())
    patch+=result.stdout
(root/'patches/monterey-shared-window-trace.patch').write_bytes(patch)
report={'purpose':'Match pinned Apple XNU 8020 x86_64 cache window; retain chroot rejection and add trace-level-2 syscall536 request/result diagnostics','old':old,'new':new,'reference_sha256':sha(reference.read_bytes()),'before':{'header':sha(before_h.encode()),'vm_unix':sha(before_c.encode())},'after':{'header':sha(after_h.encode()),'vm_unix':sha(after_c.encode())},'patch_sha256':sha(patch),'runtime_tested':False,'required':['Build kernel and isolated cache','Catalina backward boot/cache regression','Monterey actual-root boot; do not bypass the syscall chroot policy']}
(root/'logs/monterey-shared-window-source.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
