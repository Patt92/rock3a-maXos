from pathlib import Path
import re
root=Path('/mnt/build/ravynOS'); src=root/'src/ravynos/Kernel/xnu'; f='osfmk/kern/ipc_tt.c'
def edit(f,old,new,n=1):
 p=src/f; s=p.read_text(); count=s.count(old)
 assert count>=n,(f,old,count,n)
 p.write_text(s.replace(old,new,n))
edit(f,'ipc_port_t old_kport, new_kport;','ipc_port_t old_kport, new_kport;\n\tipc_port_t old_readport, new_readport;')
edit(f,'\titk_lock(task);\n\n\told_kport = task->itk_self;','\tnew_readport = ipc_kobject_alloc_port((ipc_kobject_t)task, IKOT_TASK_READ,\n\t    IPC_KOBJECT_ALLOC_NONE);\n\n\titk_lock(task);\n\n\told_kport = task->itk_self;')
edit(f,'\t\tipc_port_dealloc_kernel(new_kport);','\t\tipc_port_dealloc_kernel(new_kport);\n\t\tipc_port_dealloc_kernel(new_readport);')
edit(f,'\told_sself = task->itk_sself;','\told_readport = task->itk_read;\n\ttask->itk_read = new_readport;\n\tif (old_readport != IP_NULL) {\n\t\tipc_kobject_set(old_readport, IKO_NULL, IKOT_NONE);\n\t}\n\n\told_sself = task->itk_sself;')
edit(f,'\tipc_port_dealloc_kernel(old_kport);','\tipc_port_dealloc_kernel(old_kport);\n\tif (old_readport != IP_NULL) {\n\t\tipc_port_dealloc_kernel(old_readport);\n\t}')
edit(f,'ip_kotype(port) == IKOT_TASK_NAME))','ip_kotype(port) == IKOT_TASK_NAME ||\n\t\t    ip_kotype(port) == IKOT_TASK_READ))')
# Separate conversion keeps every preexisting task_inspect and task/control caller rejecting READ.
insert='''/* Genuine READ input conversion. The port lock pins the kobject until referenced.
 * Do not broaden inspect/control converters: their old port-returning APIs can
 * otherwise upgrade a read capability into task or thread control rights. */
task_read_t
convert_port_to_task_read(ipc_port_t port)
{
    task_t task = TASK_NULL;
    if (IP_VALID(port)) {
        ip_lock(port);
        if (ip_active(port) && (ip_kotype(port) == IKOT_TASK ||
            ip_kotype(port) == IKOT_TASK_READ)) {
            task_t candidate = (task_t)ip_get_kobject(port);
            if (candidate != TASK_NULL &&
                task_conversion_eval(current_task(), candidate) == KERN_SUCCESS) {
                task_reference_internal(candidate);
                task = candidate;
            }
        }
        ip_unlock(port);
    }
    return task;
}

/* Consume the caller task reference, vend only the distinct READ send right. */
ipc_port_t
convert_task_read_to_port(task_read_t task)
{
    ipc_port_t port = IP_NULL;
    itk_lock(task);
    if (task->itk_self != IP_NULL && task->itk_read != IP_NULL) {
        ip_lock(task->itk_read);
        boolean_t enabled = ip_active(task->itk_read) &&
            ip_kotype(task->itk_read) == IKOT_TASK_READ;
        ip_unlock(task->itk_read);
        if (enabled) {
            port = ipc_port_make_send(task->itk_read);
        }
    }
    itk_unlock(task);
    task_deallocate(task);
    return port;
}

/* Preserve Catalina's task-lock/map swap-reference ownership protocol. */
vm_map_t
convert_port_to_map_read(ipc_port_t port)
{
    int tries = 0;
    while (IP_VALID(port)) {
        task_t task;
        ip_lock(port);
        if (!ip_active(port) || (ip_kotype(port) != IKOT_TASK &&
            ip_kotype(port) != IKOT_TASK_READ)) {
            ip_unlock(port);
            return VM_MAP_NULL;
        }
        task = (task_t)ip_get_kobject(port);
        if (task == TASK_NULL || task_conversion_eval(current_task(), task)) {
            ip_unlock(port);
            return VM_MAP_NULL;
        }
        if (task_lock_try(task)) {
            vm_map_t map = VM_MAP_NULL;
            ip_unlock(port);
            if (task->active) {
                map = task->map;
                vm_map_reference_swap(map);
            }
            task_unlock(task);
            return map;
        }
        ip_unlock(port);
        mutex_pause(++tries);
    }
    return VM_MAP_NULL;
}

'''
p=src/f; s=p.read_text(); where=s.index('static task_inspect_t\nconvert_port_to_task_inspect_locked('); s=s[:where]+insert+s[where:]; p.write_text(s)
edit('osfmk/kern/task.c','task = convert_port_to_task(task_port);','task = convert_port_to_task_read(task_port);')
# MIG vm_map_read_t is a wire port alias with the existing C vm_map_t type and destructor.
edit('osfmk/mach/mach_types.defs','type vm_task_entry_t = mach_port_t','type vm_map_read_t = mach_port_t\n\t\tcusertype: vm_map_t\n#if KERNEL_SERVER\n\t\tintran: vm_map_t convert_port_to_map_read(mach_port_t)\n\t\tdestructor: vm_map_deallocate(vm_map_t)\n#endif\n\t\t;\n\ntype vm_task_entry_t = mach_port_t')
# Alter only audited read/query routines; no remap, memory-entry or write converter changes.
for f,names in [('osfmk/mach/mach_vm.defs',['mach_vm_read','vm_read','mach_vm_read_list','vm_read_list','mach_vm_read_overwrite','vm_read_overwrite','mach_vm_page_query','vm_map_page_query','mach_vm_region_recurse','vm_region_recurse_64','mach_vm_region','vm_region_64','mach_vm_page_info','mach_vm_page_range_query']),('osfmk/mach/vm_map.defs',['vm_region','vm_read','vm_read_list','vm_read_overwrite','vm_map_page_query','vm_region_recurse','vm_region_recurse_64','vm_region_64'])]:
 p=src/f; s=p.read_text(); parts=re.split(r'(?=\broutine\b)',s)
 for i,part in enumerate(parts):
  if not part.startswith('routine'): continue
  head=part.split(';',1)[0]
  # #if branches can split routine headers; only change the block containing target argument.
  if any(re.search(r'\b'+re.escape(n)+r'\b',head) for n in names):
   parts[i]=re.sub(r'((?:target_task|target_map)\s*:\s*)vm_map_t',r'\1vm_map_read_t',part,count=1)
 p.write_text(''.join(parts))
edit('osfmk/mach/task_access.defs','/* vim: set ft=c : */','/* Appended Monterey flavor-aware request: preserve the old routine IDs. */\nroutine check_task_access_with_flavor(\n        task_access_port : mach_port_t;\n        calling_pid : int32_t;\n        calling_gid : uint32_t;\n        target_pid : int32_t;\n        flavor : int32_t;\n        ServerAuditToken caller_cred : audit_token_t);\n\n/* vim: set ft=c : */')
edit('bsd/kern/syscalls.master','539 AUE_NULL ALL { int nosys(void); }','539 AUE_NULL ALL { int task_read_for_pid(mach_port_name_t target_tport, int pid, mach_port_name_t *t); }')
# Conservative existing MAC hook while proc reference is live; flavor-aware taskgated.
f='bsd/vm/vm_unix.c'; p=src/f; s=p.read_text(); idx=s.index('/*\n *\tRoutine:\ttask_name_for_pid')
code='''/*
 * Monterey syscall 539. The READ capability is genuine; the initial supported
 * methods are task_info and audited VM reads/queries. Other methods reject it.
 * Preserve the Catalina binary MAC policy ABI: use the existing stronger
 * get-task hook conservatively, rather than modifying registered policy layout.
 */
int
task_read_for_pid(struct proc *caller __unused,
    struct task_read_for_pid_args *args, int *ret)
{
    task_t anchor = TASK_NULL;
    task_read_t task = TASK_READ_NULL;
    proc_t target = PROC_NULL;
    ipc_port_t access = IP_NULL;
    mach_port_name_t name = MACH_PORT_NULL;
    boolean_t self = FALSE;
    int error = 0;

    if (args->pid == 0) { error = EPERM; goto out; }
    anchor = port_name_to_task(args->target_tport);
    if (anchor == TASK_NULL) { error = EINVAL; goto out; }
    target = proc_find(args->pid);
    if (target == PROC_NULL) { error = ESRCH; goto out; }
    self = target == current_proc();
    if (!task_for_pid_posix_check(target)) { error = EPERM; goto out; }
    if (target->task == TASK_NULL) { goto out; }
#if CONFIG_MACF
    /* Conservative: a READ-only grant denied by the old CONTROL hook stays denied. */
    if (mac_proc_check_get_task(kauth_cred_get(), target)) {
        error = EPERM; goto out;
    }
#endif
    task = target->task;
    task_reference(task);
    proc_rele(target);
    target = PROC_NULL;
    if (!kauth_cred_issuser(kauth_cred_get()) && !self &&
        task_get_task_access_port(task, &access) == 0 && access != IP_NULL) {
        if (access == IP_DEAD) { error = EACCES; goto out; }
        error = check_task_access_with_flavor(access, proc_selfpid(),
            kauth_getgid(), args->pid, TASK_FLAVOR_READ);
        if (error != MACH_MSG_SUCCESS) {
            error = error == MACH_RCV_INTERRUPTED ? EINTR : EPERM;
            goto out;
        }
    }
    if (is_corpsetask(task)) { error = EACCES; goto out; }
    name = ipc_port_copyout_send(convert_task_read_to_port(task),
        get_task_ipcspace(current_task()));
    task = TASK_READ_NULL; /* conversion consumed the reference */
out:
    if (target != PROC_NULL) { proc_rele(target); }
    if (IP_VALID(access)) { ipc_port_release_send(access); }
    if (task != TASK_READ_NULL) { task_deallocate(task); }
    if (anchor != TASK_NULL) { task_deallocate(anchor); }
    /* Match the reference syscall's output/error convention, including copyout. */
    (void)copyout((char *)&name, args->t, sizeof(name));
    *ret = error;
    return error;
}

'''
s=s[:idx]+code+s[idx:]; p.write_text(s)
# public prototype sits next to task_for_pid where available
p=src/'bsd/sys/proc.h'; s=p.read_text(); m=re.search(r'^.*task_for_pid\(.*$',s,re.M)
assert m
s=s[:m.end()]+'\nint task_read_for_pid(unsigned int target_tport, int pid, unsigned int *t);'+s[m.end():]; p.write_text(s)
print('staging continuation completed')
