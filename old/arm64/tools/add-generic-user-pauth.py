from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';x=r/'src/ravynos/Kernel/xnu'
def edit(rel,name,fn):
 p=x/rel;b=a/'build/source-before'/name;assert not b.exists();shutil.copy2(p,b);s=fn(p.read_text());p.write_text(s);(a/'docs'/(name+'.patch')).write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)
def taskh(s):
 needle='#else\n#define MACHINE_TASK \\\n\tvoid*                   task_debug;'
 assert needle in s
 return s.replace(needle,'''#elif defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
/* Architectural PAuth reference path, independent of Apple's PAC registers. */
#define MACHINE_TASK \\
    void* task_debug; \\
    uint64_t ravyn_user_pauth_keys[10];
#else
#define MACHINE_TASK \\
\tvoid*                   task_debug;''')
edit('osfmk/arm/task.h','arm-task-before-generic-pauth.h',taskh)
code=r'''
#if defined(ARM64_BOARD_CONFIG_BCM2837)
#include <pexpert/pexpert.h>
extern void read_random(void *, unsigned int);

boolean_t
ravyn_arm64e_reference_enabled(void)
{
    int optin = 0;
    uint64_t isar1;
    if (!PE_parse_boot_argn("ravyn_arm64e", &optin, sizeof(optin)) || optin != 1)
        return FALSE;
    __asm__ volatile("mrs %0, ID_AA64ISAR1_EL1" : "=r"(isar1));
    return (isar1 & 0xff0) != 0 && (isar1 & 0xff000000) != 0;
}

void
ravyn_user_pauth_exec(task_t task)
{
    if (ravyn_arm64e_reference_enabled())
        read_random(task->ravyn_user_pauth_keys, sizeof(task->ravyn_user_pauth_keys));
}

/* Called with interrupts masked, immediately before EL0 register restoration.
 * Every return reloads this task's keys, covering scheduling and CPU migration.
 * The kernel itself continues using its ordinary unsigned ARM64 ABI. */
void
ravyn_user_pauth_restore(thread_t thread)
{
    if (!ravyn_arm64e_reference_enabled())
        return;
    const uint64_t *k = thread->task->ravyn_user_pauth_keys;
#define KEY(reg, index) __asm__ volatile("msr " reg ", %0" :: "r"(k[index]) : "memory")
    KEY("S3_0_C2_C1_0",0); KEY("S3_0_C2_C1_1",1);
    KEY("S3_0_C2_C1_2",2); KEY("S3_0_C2_C1_3",3);
    KEY("S3_0_C2_C2_0",4); KEY("S3_0_C2_C2_1",5);
    KEY("S3_0_C2_C2_2",6); KEY("S3_0_C2_C2_3",7);
    KEY("S3_0_C2_C3_0",8); KEY("S3_0_C2_C3_1",9);
#undef KEY
    uint64_t control;
    __asm__ volatile("mrs %0, SCTLR_EL1" : "=r"(control));
    control |= (1ULL<<31) | (1ULL<<30) | (1ULL<<27) | (1ULL<<13);
    __asm__ volatile("msr SCTLR_EL1, %0\n\tisb" :: "r"(control) : "memory");
}
#endif
'''
def taskc(s):
 needle='''    __unused boolean_t memory_inherit)
{
}''';assert s.count(needle)==1
 s=s.replace(needle,'''    __unused boolean_t memory_inherit)
{
#if defined(ARM64_BOARD_CONFIG_BCM2837)
    extern void ravyn_user_pauth_exec(task_t);
    if (memory_inherit && parent_task != TASK_NULL)
        memcpy(new_task->ravyn_user_pauth_keys, parent_task->ravyn_user_pauth_keys,
            sizeof(new_task->ravyn_user_pauth_keys));
    else
        ravyn_user_pauth_exec(new_task);
#endif
}''');return s+code
edit('osfmk/arm64/machine_task.c','arm-machine-task-before-generic-pauth.c',taskc)
def execs(s):
 needle='\ttask_set_mach_header_address(task, result->mach_header);';assert s.count(needle)==1
 return s.replace(needle,needle+'''
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
    extern void ravyn_user_pauth_exec(task_t);
    ravyn_user_pauth_exec(task);
#endif
''')
edit('bsd/kern/kern_exec.c','arm-exec-before-generic-pauth.c',execs)
def ret(s):
 needle='exception_return_unint_tpidr_x3:\n\tmov\t\tsp, x21';assert s.count(needle)==1
 return s.replace(needle,'''exception_return_unint_tpidr_x3:
#if defined(ARM64_BOARD_CONFIG_BCM2837)
    ldr w0, [x21, SS64_CPSR]
    tbnz w0, PSR64_MODE_EL_SHIFT, Lravyn_pauth_skip_el1
    mov x0, x3
    bl EXT(ravyn_user_pauth_restore)
    mrs x3, TPIDR_EL1
Lravyn_pauth_skip_el1:
#endif
\tmov\t\tsp, x21''')
edit('osfmk/arm64/locore.s','arm-return-before-generic-pauth.s',ret)
def grade(s):
 needle='\t\t\tcase CPU_SUBTYPE_ARM64_ALL:\n\t\t\t\treturn 9;';assert s.count(needle)==1
 return s.replace(needle,needle+'''
#if defined(ARM64_BOARD_CONFIG_BCM2837)
            case CPU_SUBTYPE_ARM64E: {
                extern boolean_t ravyn_arm64e_reference_enabled(void);
                return ravyn_arm64e_reference_enabled() ? 8 : 0;
            }
#endif''')
edit('bsd/dev/arm/kern_machdep.c','arm-grade-before-generic-pauth.c',grade)
p=a/'tools/prepare-pi3-kernel.py';s=p.read_text().replace("p.add_argument('--reference-cpu',choices=['max']);", "p.add_argument('--reference-cpu',choices=['max']);p.add_argument('--arm64e-reference',action='store_true');")
s=s.replace("cl+=b' rd=md0'", "if a.arm64e_reference:assert a.reference_cpu=='max'\ncl+=b' ravyn_arm64e=1' if a.arm64e_reference else b'';cl+=b' rd=md0'")
s=s.replace("m['scope']='Same peripheral core model, extended CPU reference experiment only'", "m['scope']='Same peripheral core model, extended CPU reference experiment only'\n m['arm64e_optin']=a.arm64e_reference")
p.write_text(s)