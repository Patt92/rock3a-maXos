from pathlib import Path
import json,re,subprocess
r=Path('/mnt/build/ravynOS'); s=r/'src/ravynos/Kernel/xnu'; before=r/'build/task-read-backport-before'; checks=[]
def check(name,ok):
 checks.append({'name':name,'pass':bool(ok)})
ipc=(s/'osfmk/kern/ipc_tt.c').read_text()
for name in ['convert_port_to_locked_task','convert_port_to_locked_task_inspect','convert_port_to_task_locked','convert_port_to_task_inspect_locked','convert_port_to_space','convert_port_to_space_inspect','convert_port_to_map']:
 # Extract implementation body with balanced braces; prototypes do not occur in this C file.
 def body(text):
  m=re.search(r'\n'+name+r'\s*\([^;]*?\)\s*\{',text,re.S); assert m,name
  start=m.end()-1; depth=0
  for k in range(start,len(text)):
   if text[k]=='{': depth+=1
   if text[k]=='}':
    depth-=1
    if depth==0:return text[start:k+1]
 check(name+'_unchanged',body(ipc)==body((before/'osfmk/kern/ipc_tt.c').read_text()))
for f in ['osfmk/mach/mach_vm.defs','osfmk/mach/vm_map.defs']:
 current=(s/f).read_text(); original=(before/f).read_text()
 check(f+'_only_target_type_changes',current.replace('vm_map_read_t','vm_map_t')==original)
 check(f+'_read_inputs_present','vm_map_read_t' in current)
task_header=(s/'osfmk/kern/task.h').read_text()
old_task_header=(before/'osfmk/kern/task.h').read_text()
check('all_established_task_fields_preserved',task_header[task_header.index('struct task {'):task_header.index('uint32_t loadTag;')]==old_task_header[old_task_header.index('struct task {'):old_task_header.index('uint32_t loadTag;')])
check('read_kobject_45','#define IKOT_TASK_READ                  45' in (s/'osfmk/kern/ipc_kobject.h').read_text())
check('read_no_unsafe_inspect_broadening','IKOT_TASK_READ' not in ipc[ipc.index('static task_inspect_t\nconvert_port_to_task_inspect_locked'):ipc.index('static task_inspect_t\nconvert_port_to_task_inspect_locked')+550])
check('syscall539_live','539 AUE_NULL ALL { int task_read_for_pid(' in (s/'bsd/kern/syscalls.master').read_text())
check('flavor_rpc_appended',(s/'osfmk/mach/task_access.defs').read_text().index('routine check_task_access_with_flavor')>(s/'osfmk/mach/task_access.defs').read_text().index('routine find_code_signature'))
check('mac_policy_binary_abi_unchanged',subprocess.run(['git','diff','--quiet','--','security/mac_framework.h','security/mac_policy.h','security/mac_process.c'],cwd=s).returncode==0)
proc=subprocess.run(['git','diff','--check'],cwd=s,capture_output=True,text=True); check('git_diff_check',proc.returncode==0)
report={'kind':'host_static_boundary_checks_not_runtime','checks':checks,'pass':all(x['pass'] for x in checks),'diff_check_output':proc.stdout+proc.stderr}
(r/'logs/task-read-static-checks.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2)); raise SystemExit(0 if report['pass'] else 1)
