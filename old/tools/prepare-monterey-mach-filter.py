from pathlib import Path
import re,shutil,json
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
files=["bsd/sys/proc.h","bsd/kern/kern_proc.c","osfmk/kern/task.h","osfmk/kern/task.c","security/mac_mach_internal.h","osfmk/kern/ipc_kobject.c","osfmk/kern/ipc_kobject.h","osfmk/kern/syscall_sw.c","osfmk/kern/syscall_sw.h","osfmk/i386/bsd_i386.c","config/Private.exports"]
b=r/"build/monterey-mach-filter-before";b.mkdir()
for f in files:
 p=b/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,z):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a,s.count(a));p.write_text(s.replace(a,z))
# Public descriptor is exact pinned layout/prototypes; no proc struct replacement.
s=(ref/"bsd/sys/proc.h").read_text();a=s.index("#define SYSCALL_MASK_UNIX");end=s.index("extern size_t proc_get_syscall_filter_mask_size",a);decl=s[a:end]
edit("bsd/sys/proc.h","#define SYSCALL_MASK_UNIX 0",decl.strip())
internal=r'''
/* Explicit task-filter backend. Masks remain policy-owned borrowed bitstrings,
 * just as the legacy UNIX mask; owners must keep installed masks alive. */
typedef int (*mac_task_mach_filter_cbfunc_t)(struct proc *, int);
typedef int (*mac_task_kobj_filter_cbfunc_t)(struct proc *, int, int);
extern int mach_kobj_count;
extern int mach_trap_count;
int ipc_kobject_set_kobjidx(int, int);
void mac_task_set_mach_filter_mask(struct task *, uint8_t *);
void mac_task_set_kobj_filter_mask(struct task *, uint8_t *);
uint8_t *task_get_mach_trap_filter_mask(struct task *);
uint8_t *task_get_mach_kobj_filter_mask(struct task *);
void task_copy_filter_masks(struct task *, struct task *);
int mac_task_register_filter_callbacks(mac_task_mach_filter_cbfunc_t,
    mac_task_kobj_filter_cbfunc_t);
int mac_task_check_mach_filter(struct task *, struct proc *, int);
int mac_task_check_kobj_filter(struct task *, struct proc *, int, int);
'''
edit("security/mac_mach_internal.h","#if CONFIG_MACF\nvoid mac_policy_init(void);","#if CONFIG_MACF\n"+internal+"\nvoid mac_policy_init(void);")
edit("osfmk/kern/task.h","\tstruct ipc_port *itk_read;      /* task-owned READ receive right; no task ref */","\tstruct ipc_port *itk_read;      /* task-owned READ receive right; no task ref */\n#if CONFIG_MACF\n\tuint8_t *ravyn_mach_trap_filter_mask;\n\tuint8_t *ravyn_mach_kobj_filter_mask;\n#endif")
edit("osfmk/kern/task.c","#include <security/mac_mach_internal.h>","#include <security/mac_mach_internal.h>\n#include <kern/syscall_sw.h>")
# Declaration before task_init; immutable published configurations are never freed.
edit("osfmk/kern/task.c","#include <security/mac_mach_internal.h>","#include <security/mac_mach_internal.h>\n#if CONFIG_MACF\nstatic lck_mtx_t mac_filter_registration_lock;\n#endif")
edit("osfmk/kern/task.c","\tlck_mtx_init(&tasks_threads_lock, &task_lck_grp, &task_lck_attr);","\tlck_mtx_init(&tasks_threads_lock, &task_lck_grp, &task_lck_attr);\n#if CONFIG_MACF\n\tlck_mtx_init(&mac_filter_registration_lock, &task_lck_grp, &task_lck_attr);\n#endif")
edit("osfmk/kern/task.c","\tnew_task->crash_label = NULL;","\tnew_task->crash_label = NULL;\n\tnew_task->ravyn_mach_trap_filter_mask = NULL;\n\tnew_task->ravyn_mach_kobj_filter_mask = NULL;\n\tif (parent_task != TASK_NULL) {\n\t\ttask_copy_filter_masks(new_task, parent_task);\n\t}")
edit("osfmk/kern/task.c","\tdst_task->vtimers = src_task->vtimers;","\tdst_task->vtimers = src_task->vtimers;\n#if CONFIG_MACF\n\ttask_copy_filter_masks(dst_task, src_task);\n#endif")
p=x/"osfmk/kern/task.c";p.write_text(p.read_text()+r'''
#if CONFIG_MACF
struct ravyn_filter_callbacks {
    mac_task_mach_filter_cbfunc_t mach;
    mac_task_kobj_filter_cbfunc_t kobj;
};
/* At most two publications: one callback then the other, or both at once.
 * Published slots are immutable, so lock-free readers cannot see a torn pair. */
static struct ravyn_filter_callbacks mac_filter_configs[3];
static const struct ravyn_filter_callbacks *mac_filter_active;
static unsigned int mac_filter_generation;

uint8_t *
task_get_mach_trap_filter_mask(task_t task)
{
    return os_atomic_load(&task->ravyn_mach_trap_filter_mask, acquire);
}

uint8_t *
task_get_mach_kobj_filter_mask(task_t task)
{
    return os_atomic_load(&task->ravyn_mach_kobj_filter_mask, acquire);
}

void
mac_task_set_mach_filter_mask(task_t task, uint8_t *mask)
{
    os_atomic_store(&task->ravyn_mach_trap_filter_mask, mask, release);
}

void
mac_task_set_kobj_filter_mask(task_t task, uint8_t *mask)
{
    os_atomic_store(&task->ravyn_mach_kobj_filter_mask, mask, release);
}

void
task_copy_filter_masks(task_t new_task, task_t old_task)
{
    mac_task_set_mach_filter_mask(new_task, task_get_mach_trap_filter_mask(old_task));
    mac_task_set_kobj_filter_mask(new_task, task_get_mach_kobj_filter_mask(old_task));
}

int
mac_task_register_filter_callbacks(mac_task_mach_filter_cbfunc_t mach,
    mac_task_kobj_filter_cbfunc_t kobj)
{
    int error = KERN_SUCCESS;
    if (mach == NULL && kobj == NULL) return KERN_SUCCESS;
    lck_mtx_lock(&mac_filter_registration_lock);
    const struct ravyn_filter_callbacks *old = mac_filter_active;
    if ((mach && old && old->mach) || (kobj && old && old->kobj)) {
        error = KERN_FAILURE;
        goto out;
    }
    assert(mac_filter_generation < 2);
    struct ravyn_filter_callbacks *next = &mac_filter_configs[++mac_filter_generation];
    next->mach = mach ? mach : old ? old->mach : NULL;
    next->kobj = kobj ? kobj : old ? old->kobj : NULL;
    os_atomic_store(&mac_filter_active, next, release);
out:
    lck_mtx_unlock(&mac_filter_registration_lock);
    return error;
}

int
mac_task_check_mach_filter(task_t task, struct proc *p, int number)
{
    if (number < 0 || number >= mach_trap_count) return KERN_INVALID_ARGUMENT;
    uint8_t *mask = task_get_mach_trap_filter_mask(task);
    if (mask == NULL || (mask[number >> 3] & (1U << (number & 7)))) return KERN_SUCCESS;
    const struct ravyn_filter_callbacks *cbs = os_atomic_load(&mac_filter_active, acquire);
    /* A configured evaluate bit must never become a bypass before registration. */
    return cbs && cbs->mach ? cbs->mach(p, number) : KERN_NO_ACCESS;
}

int
mac_task_check_kobj_filter(task_t task, struct proc *p, int message_id, int index)
{
    uint8_t *mask = task_get_mach_kobj_filter_mask(task);
    if (mask == NULL) return KERN_SUCCESS;
    /* Old native MIG routines absent from donor's mapping remain fail-closed. */
    if (index < 0 || index >= mach_kobj_count) return KERN_NO_ACCESS;
    if (mask[index >> 3] & (1U << (index & 7))) return KERN_SUCCESS;
    const struct ravyn_filter_callbacks *cbs = os_atomic_load(&mac_filter_active, acquire);
    return cbs && cbs->kobj ? cbs->kobj(p, message_id, index) : KERN_NO_ACCESS;
}
#endif /* CONFIG_MACF */
''')
# API family validates entries, not bitstring byte count.
edit("bsd/kern/kern_proc.c","size_t\nproc_get_syscall_filter_mask_size(int which)","size_t\nproc_get_syscall_filter_mask_size(int which)")
p=x/"bsd/kern/kern_proc.c";s=p.read_text()
# Includes are explicit; the existing UNIX state remains unchanged.
anchor="#include <sys/proc_internal.h>";assert s.count(anchor)==1;s=s.replace(anchor,anchor+"\n#include <security/mac_mach_internal.h>",1)
a=s.index("size_t\nproc_get_syscall_filter_mask_size(");end=s.index("\nbool\nproc_is_traced(",a)
old=s[a:end];assert "p->syscall_filter_mask = maskptr;" in old
new=r'''size_t
proc_get_syscall_filter_mask_size(int which)
{
    switch (which) {
    case SYSCALL_MASK_UNIX: return nsysent;
#if CONFIG_MACF
    case SYSCALL_MASK_MACH: return mach_trap_count;
    case SYSCALL_MASK_KOBJ: return mach_kobj_count;
#endif
    default: return 0;
    }
}

int
proc_set_syscall_filter_mask(proc_t p, int which, unsigned char *maskptr, size_t masklen)
{
    if (p == PROC_NULL) return EINVAL;
#if DEVELOPMENT || DEBUG
    if (syscallfilter_disable) return KERN_SUCCESS;
#endif
    size_t entries = proc_get_syscall_filter_mask_size(which);
    if (entries == 0 || (maskptr != NULL && masklen != entries)) return EINVAL;
    switch (which) {
    case SYSCALL_MASK_UNIX:
        p->syscall_filter_mask = maskptr;
        return KERN_SUCCESS;
#if CONFIG_MACF
    case SYSCALL_MASK_MACH:
        if (p->task == TASK_NULL) return EINVAL;
        mac_task_set_mach_filter_mask(p->task, maskptr);
        return KERN_SUCCESS;
    case SYSCALL_MASK_KOBJ:
        if (p->task == TASK_NULL) return EINVAL;
        mac_task_set_kobj_filter_mask(p->task, maskptr);
        return KERN_SUCCESS;
#endif
    default: return EINVAL;
    }
}

int
proc_set_syscall_filter_callbacks(syscall_filter_cbs_t cbs)
{
    if (cbs == NULL || cbs->version != SYSCALL_FILTER_CALLBACK_VERSION) return EINVAL;
    /* The pinned donor has NULL here. A new UNIX callback needs its own path;
     * legacy UNIX MAC enforcement continues through its existing hook. */
    if (cbs->unix_filter_cbfunc != NULL) return ENOTSUP;
#if CONFIG_MACF
    if (mac_task_register_filter_callbacks(cbs->mach_filter_cbfunc,
        cbs->kobj_filter_cbfunc) != KERN_SUCCESS) return EPERM;
    return 0;
#else
    return ENOTSUP;
#endif
}

int
proc_set_syscall_filter_index(int which, int number, int index)
{
#if CONFIG_MACF
    if (which != SYSCALL_MASK_KOBJ || index < 0 || index >= mach_kobj_count) return EINVAL;
    return ipc_kobject_set_kobjidx(number, index) == KERN_SUCCESS ? 0 : ENOENT;
#else
    (void)which; (void)number; (void)index;
    return ENOTSUP;
#endif
}
'''
s=s[:a]+new+s[end:];p.write_text(s)
edit("config/Private.exports","_proc_set_syscall_filter_mask","_proc_set_syscall_filter_mask\n_proc_set_syscall_filter_callbacks\n_proc_set_syscall_filter_index")
# Private kernel hash table has no kext ABI. No external task/proc offsets move.
edit("osfmk/kern/ipc_kobject.h","extern void ipc_kobject_init(void);","extern void ipc_kobject_init(void);\nextern kern_return_t ipc_kobject_set_kobjidx(int, int);")
edit("osfmk/kern/ipc_kobject.c","\tint size;\n#if     MACH_COUNTERS","\tint size;\n\tint kobjidx;\n#if     MACH_COUNTERS")
edit("osfmk/kern/ipc_kobject.c","static int mig_table_max_displ;","static int mig_table_max_displ;\nint mach_kobj_count;")
edit("osfmk/kern/ipc_kobject.c","\tmach_msg_id_t j, pos, nentry, range;\n","\tmach_msg_id_t j, pos, nentry, range;\n\tfor (i = 0; i < MAX_MIG_ENTRIES; i++) mig_buckets[i].kobjidx = -1;\n")
edit("osfmk/kern/ipc_kobject.c","\t\t\t\tmig_buckets[pos].num = nentry;","\t\t\t\tmach_kobj_count++;\n\t\t\t\tmig_buckets[pos].num = nentry;")
edit("osfmk/kern/ipc_kobject.c",'\tprintf("mig_table_max_displ = %d\\n", mig_table_max_displ);','\tmach_kobj_count += 32; /* pinned reference extension reserve */\n\tprintf("mig_table_max_displ = %d mach_kobj_count = %d\\n", mig_table_max_displ, mach_kobj_count);')
helper=r'''
kern_return_t
ipc_kobject_set_kobjidx(int message_id, int index)
{
    if (index < 0 || index >= mach_kobj_count) return KERN_INVALID_ARGUMENT;
    unsigned int position = (unsigned int)MIG_HASH(message_id);
    int remaining = mig_table_max_displ;
    mig_hash_t *entry;
    do {
        entry = &mig_buckets[position++ % MAX_MIG_ENTRIES];
    } while (message_id != entry->num && entry->num && --remaining);
    if (!entry->routine || message_id != entry->num) return KERN_INVALID_ARGUMENT;
    os_atomic_store(&entry->kobjidx, index, release);
    return KERN_SUCCESS;
}

'''
edit("osfmk/kern/ipc_kobject.c","void\nipc_kobject_init(void)",helper+"void\nipc_kobject_init(void)")
edit("osfmk/kern/ipc_kobject.c","\t\t\t(*ptr->routine)(request->ikm_header, reply->ikm_header);",r'''#if CONFIG_MACF
            int filter_error = mac_task_check_kobj_filter(current_task(),
                current_proc(), request_msgh_id, os_atomic_load(&ptr->kobjidx, acquire));
            if (filter_error != KERN_SUCCESS) {
                ((mig_reply_error_t *)reply->ikm_header)->RetCode = filter_error;
            } else
#endif
            {
                (*ptr->routine)(request->ikm_header, reply->ikm_header);
            }''')
# Parallel return-kind metadata preserves mach_trap_t/table ABI.
s=(ref/"osfmk/kern/syscall_sw.c").read_text();ports=[]
for line in s.splitlines():
 if ".mach_trap_returns_port = 1" in line:
  m=re.search(r"/\*\s*(\d+)\s*\*/\s*MACH_TRAP\((\w+),",line);assert m,line
  idx,name=int(m[1]),m[2]
  assert re.search(r"/\*\s*"+str(idx)+r"\s*\*/\s*MACH_TRAP\("+name+r",",(x/"osfmk/kern/syscall_sw.c").read_text()),(idx,name)
  ports.append((idx,name))
p=x/"osfmk/kern/syscall_sw.c";p.write_text(p.read_text()+"\n/* Exact pinned reference port-return classification; trap table ABI unchanged. */\nint\nmac_mach_trap_returns_port(int number)\n{\n    switch (number) {\n"+"".join(f"    case {idx}: /* {name} */\n" for idx,name in ports)+"        return 1;\n    default: return 0;\n    }\n}\n")
edit("osfmk/kern/syscall_sw.h","extern int\t\t\tmach_trap_count;","extern int\t\t\tmach_trap_count;\nextern int mac_mach_trap_returns_port(int);")
p=x/"osfmk/i386/bsd_i386.c";s=p.read_text()
# Use an existing include as a reliable local anchor.
anchor="#include <kern/syscall_sw.h>";assert anchor in s;s=s.replace(anchor,anchor+"\n#include <security/mac_mach_internal.h>",1)
old="\tretval = mach_call(&args);";assert s.count(old)==1
s=s.replace(old,r'''#if CONFIG_MACF
    retval = mac_task_check_mach_filter(current_task(), (struct proc *)get_bsdtask_info(current_task()), call_number);
    if (retval != KERN_SUCCESS) {
        if (mac_mach_trap_returns_port(call_number)) retval = MACH_PORT_NULL;
    } else
#endif
    {
        retval = mach_call(&args);
    }''')
old="\tregs->rax = (uint64_t)mach_call((void *)&args);";assert s.count(old)==1
s=s.replace(old,r'''#if CONFIG_MACF
    int filter_error = mac_task_check_mach_filter(current_task(), (struct proc *)get_bsdtask_info(current_task()), call_number);
    if (filter_error != KERN_SUCCESS) {
        regs->rax = mac_mach_trap_returns_port(call_number) ? MACH_PORT_NULL : filter_error;
    } else
#endif
    {
        regs->rax = (uint64_t)mach_call((void *)&args);
    }''')
p.write_text(s)
(r/"logs/monterey-mach-filter-source.json").write_text(json.dumps({"files":files,"port_return_traps":ports,"task_layout":"two appended pointers; established offsets preserved","mask_ownership":"borrowed policy-owned; no copies or policy storage frees","registration":"at most two immutable configs, transactional pair validation under mutex; acquire/release publication","unmapped_mig_with_mask":"conservative KERN_NO_ACCESS; default legacy tasks unaffected","native_tested":False},indent=2)+"\n")
print("Mach/KOBJ masks, real dispatch decisions, mapping and transactional registration implemented; build pending.")
