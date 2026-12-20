from pathlib import Path
import subprocess
r=Path('/mnt/build/ravynOS'); x=r/'src/ravynos/Kernel/xnu'; b=r/'arm64/build/source-before';b.mkdir(exist_ok=True)
p=x/'osfmk/arm64/machine_task.c';s=p.read_text();(b/'machine_task-before-function-auth.c').write_text(s)
marker='void\nravyn_user_pauth_exec(task_t task)'
insert='''/* Authenticate the ABI's process-independent function-pointer arguments.
 * Preserve authentication failure poison; never strip an unverified pointer. */
uint64_t
ravyn_auth_user_function_ptr(task_t task, uint64_t value)
{
    if (!value)
        return 0;
    boolean_t interrupts = ml_set_interrupts_enabled(FALSE);
    uint64_t oldlo, oldhi, oldctl;
    __asm__ volatile("mrs %0, SCTLR_EL1" : "=r"(oldctl));
    __asm__ volatile("mrs %0, S3_0_C2_C1_0\\n\\tmrs %1, S3_0_C2_C1_1"
        : "=r"(oldlo), "=r"(oldhi));
    __asm__ volatile("msr S3_0_C2_C1_0, %0\\n\\tmsr S3_0_C2_C1_1, %1"
        :: "r"(task->ravyn_user_pauth_keys[0]),
           "r"(task->ravyn_user_pauth_keys[1]) : "memory");
    uint64_t control = oldctl | (1ULL << 31);
    __asm__ volatile("msr SCTLR_EL1, %0\\n\\tisb" :: "r"(control) : "memory");
    __asm__ volatile(".arch_extension pauth\\n\\tautiza %0" : "+r"(value));
    __asm__ volatile("msr S3_0_C2_C1_0, %0\\n\\tmsr S3_0_C2_C1_1, %1"
        :: "r"(oldlo), "r"(oldhi) : "memory");
    __asm__ volatile("msr SCTLR_EL1, %0\\n\\tisb" :: "r"(oldctl) : "memory");
    ml_set_interrupts_enabled(interrupts);
    return value;
}

'''
assert marker in s and 'ravyn_auth_user_function_ptr' not in s;s=s.replace(marker,insert+marker);p.write_text(s)
p=x/'osfmk/arm64/status.c';s=p.read_text();(b/'status-before-function-auth.c').write_text(s)
marker='''{
#if __has_feature(ptrauth_calls)
\tif (current_thread()->machine.disable_user_jop'''
pos=s.index('machine_thread_function_pointers_convert_from_user(');idx=s.index(marker,pos)
insert='''{
#if defined(ARM64_BOARD_CONFIG_BCM2837)
    extern boolean_t ravyn_arm64e_reference_enabled(void);
    extern uint64_t ravyn_auth_user_function_ptr(task_t, uint64_t);
    if (ravyn_arm64e_reference_enabled() && thread_is_64bit_addr(thread)) {
        while (count--) {
            *fptrs = ravyn_auth_user_function_ptr(thread->task, *fptrs);
            fptrs++;
        }
        return KERN_SUCCESS;
    }
#endif
#if __has_feature(ptrauth_calls)
\tif (current_thread()->machine.disable_user_jop'''
s=s[:idx]+s[idx:].replace(marker,insert,1);p.write_text(s)
with (r/'arm64/docs/arm-pthread-function-auth.patch').open('w') as f:
 for old,new in [('machine_task-before-function-auth.c','machine_task.c'),('status-before-function-auth.c','status.c')]:
  v=subprocess.run(['diff','-u',str(b/old),str(x/'osfmk/arm64'/new)],text=True,stdout=subprocess.PIPE);f.write(v.stdout)