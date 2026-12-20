#!/usr/bin/env python3
"""Backport the Big Sur 20G165 task and VM MIG wire slots to Darwin 19 XNU."""
from pathlib import Path
import shutil, subprocess, hashlib, json
r=Path('/mnt/build/ravynOS')
x=r/'src/ravynos/Kernel/xnu'
files={
 'osfmk/mach/task.defs':x/'osfmk/mach/task.defs',
 'osfmk/mach/mach_vm.defs':x/'osfmk/mach/mach_vm.defs',
 'osfmk/vm/vm_user.c':x/'osfmk/vm/vm_user.c',
 'osfmk/kern/ipc_tt.c':x/'osfmk/kern/ipc_tt.c',
}
backup=r/'arm64/build/source-before/arm-launchd-mach-rpc'
backup.mkdir(exist_ok=False)
for rel,path in files.items():
    shutil.copy2(path,backup/Path(rel).name)
def replace_once(path,old,new):
    data=path.read_text()
    if data.count(old)!=1:
        raise RuntimeError(f'expected one insertion anchor in {path}, found {data.count(old)}')
    path.write_text(data.replace(old,new,1))
task=files['osfmk/mach/task.defs']
replace_once(task,
'''/* Wire slots 3455 (mach_task_is_self), 3456 (dyld notify register). */
skip;
skip;
routine task_create_identity_token''',
'''/* Big Sur wire slot 3455: mach_task_is_self. */
#if KERNEL || (!KERNEL && !LIBSYSCALL_INTERFACE)
routine PREFIX(mach_task_is_self)(
        task            : task_name_t;
    out is_self         : boolean_t);
#else
skip;
#endif
/* Preserve Big Sur wire slot 3456: dyld process-info notification. */
skip;
routine task_create_identity_token''')
vmdefs=files['osfmk/mach/mach_vm.defs']
replace_once(vmdefs,
'''\tinout\tdispositions_count\t: mach_vm_size_t);
#else
skip;
#endif

/****************************** Legacy section ***************************/''',
'''\tinout\tdispositions_count\t: mach_vm_size_t);
#else
skip;
#endif

/*
 * Big Sur remap ABI: consume a source task send right on success, force
 * VM_FLAGS_RETURN_DATA_ADDR, and accept current/max protection in/out.
 */
#if !defined(_MACH_VM_PUBLISH_AS_LOCAL_)
routine PREFIX(KERNEL_SERVER_SUFFIX(mach_vm_remap_new)) (
#else
routine PREFIX(KERNEL_SERVER_SUFFIX(vm_remap_new)) (
#endif
        target_task     : vm_map_t;
    inout target_address : mach_vm_address_t;
        size            : mach_vm_size_t;
        mask            : mach_vm_offset_t;
        flags           : int;
#ifdef KERNEL_SERVER
        src_tport       : mach_port_t;
#else
        src_task        : vm_map_read_t;
#endif
        src_address     : mach_vm_address_t;
        copy            : boolean_t;
    inout cur_protection : vm_prot_t;
    inout max_protection : vm_prot_t;
        inheritance     : vm_inherit_t);

/****************************** Legacy section ***************************/''')
vmuser=files['osfmk/vm/vm_user.c']
new_remap='''/*
 * Big Sur mach_vm_remap_new ABI. It consumes the source task send right
 * only after a successful remap.
 */
kern_return_t
mach_vm_remap_new_external(
        vm_map_t                target_map,
        mach_vm_offset_t        *address,
        mach_vm_size_t          size,
        mach_vm_offset_t        mask,
        int                     flags,
        mach_port_t             src_tport,
        mach_vm_offset_t        memory_address,
        boolean_t               copy,
        vm_prot_t               *cur_protection,
        vm_prot_t               *max_protection,
        vm_inherit_t            inheritance)
{
        vm_tag_t tag;
        vm_map_offset_t map_addr;
        kern_return_t kr;
        vm_map_t src_map;

        flags |= VM_FLAGS_RETURN_DATA_ADDR;
        VM_GET_FLAGS_ALIAS(flags, tag);

        if (flags & ~VM_FLAGS_USER_REMAP) {
                return KERN_INVALID_ARGUMENT;
        }
        if (target_map == VM_MAP_NULL) {
                return KERN_INVALID_ARGUMENT;
        }
        if ((*cur_protection & ~VM_PROT_ALL) ||
            (*max_protection & ~VM_PROT_ALL) ||
            (*cur_protection & *max_protection) != *cur_protection) {
                return KERN_INVALID_ARGUMENT;
        }
        if ((*max_protection & (VM_PROT_WRITE | VM_PROT_EXECUTE)) ==
            (VM_PROT_WRITE | VM_PROT_EXECUTE)) {
                return KERN_PROTECTION_FAILURE;
        }

        if (copy || *max_protection == VM_PROT_READ ||
            *max_protection == VM_PROT_NONE) {
                src_map = convert_port_to_map_read(src_tport);
        } else {
                src_map = convert_port_to_map(src_tport);
        }
        if (src_map == VM_MAP_NULL) {
                return KERN_INVALID_ARGUMENT;
        }

        map_addr = (vm_map_offset_t)*address;
        kr = vm_map_remap(target_map, &map_addr, size, mask, flags,
            VM_MAP_KERNEL_FLAGS_NONE, tag, src_map, memory_address, copy,
            cur_protection, max_protection, inheritance);
        *address = map_addr;
        vm_map_deallocate(src_map);

        if (kr == KERN_SUCCESS) {
                ipc_port_release_send(src_tport);
        }
        return kr;
}

'''
replace_once(vmuser,'/*\n * mach_vm_remap -\n',new_remap+'/*\n * mach_vm_remap -\n')
ipctt=files['osfmk/kern/ipc_tt.c']
ipctt.write_text(ipctt.read_text()+'''

/*
 * mach_task_is_self - Big Sur compatibility MIG endpoint.
 * Compare the task port's resolved object with the caller's task.
 */
kern_return_t
mach_task_is_self(
        task_t task,
        boolean_t *is_self)
{
        if (task == TASK_NULL || is_self == NULL) {
                return KERN_INVALID_ARGUMENT;
        }
        *is_self = (task == current_task());
        return KERN_SUCCESS;
}
''')
patch=r/'arm64/docs/arm-launchd-mach-rpc.patch'
parts=[]
for rel,path in files.items():
    old=(backup/Path(rel).name).read_text().splitlines(keepends=True)
    new=path.read_text().splitlines(keepends=True)
    cp=subprocess.run(['diff','-u','--label','a/'+rel,'--label','b/'+rel],input=''.join(old+[]),text=True,capture_output=True)
    # Use temporary files for a stable unified diff.
    before=backup/Path(rel).name
    d=subprocess.run(['diff','-u','--label','a/'+rel,str(before),'--label','b/'+rel,str(path)],text=True,capture_output=True)
    if d.returncode not in (0,1): raise RuntimeError(d.stderr)
    parts.append(d.stdout)
patch.write_text(''.join(parts))
meta={'upstream':'Apple xnu-7195.141.2 (Big Sur 11.6 /20G165 family)',
 'changes':['task.defs wire slot 3455 mach_task_is_self','mach_vm.defs wire slot 4821 mach_vm_remap_new','mach_vm_remap_new_external with task-port rights and protection validation','mach_task_is_self compares resolved task to current_task'],
 'files':{rel:{'sha256':hashlib.sha256(path.read_bytes()).hexdigest()} for rel,path in files.items()},
 'patch':str(patch),'patch_sha256':hashlib.sha256(patch.read_bytes()).hexdigest()}
(r/'arm64/logs/arm-launchd-mach-rpc-source.json').write_text(json.dumps(meta,indent=2)+'\n')
print(json.dumps(meta,indent=2))
