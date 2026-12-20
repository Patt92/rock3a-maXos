from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';x=r/'src/ravynos/Kernel/xnu';p=x/'osfmk/arm64/machine_task.c';b=a/'build/source-before/machine-task-before-shared-keys.c';shutil.copy2(p,b);s=p.read_text();pos=s.index('\nvoid\nravyn_user_pauth_exec');s=s[:pos]+r'''
/* arm64e uses process-independent IA/DA keys for shared-cache pointers.
 * IB/DB/GA remain task-owned and are inherited across fork, renewed on exec. */
static uint64_t ravyn_shared_pauth_keys[4];
static int ravyn_shared_pauth_ready;
static void ravyn_shared_pauth_initialize(void)
{
    int expected=0;
    if (__atomic_compare_exchange_n(&ravyn_shared_pauth_ready,&expected,1,FALSE,
            __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        read_random(ravyn_shared_pauth_keys,sizeof(ravyn_shared_pauth_keys));
        __atomic_store_n(&ravyn_shared_pauth_ready,2,__ATOMIC_RELEASE);
    } else {
        while (__atomic_load_n(&ravyn_shared_pauth_ready,__ATOMIC_ACQUIRE)!=2)
            __asm__ volatile("yield");
    }
}

boolean_t
ravyn_sign_shared_cache_ptr(uint64_t value, unsigned key, uint64_t modifier,
    uint64_t *signed_value)
{
    if (!ravyn_arm64e_reference_enabled() || (key!=0 && key!=2))
        return FALSE;
    ravyn_shared_pauth_initialize();
    boolean_t interrupts=ml_set_interrupts_enabled(FALSE);
    uint64_t oldlo,oldhi,oldctl,ctl;
    __asm__ volatile("mrs %0, SCTLR_EL1" : "=r"(oldctl));
    ctl=oldctl | (1ULL<<31) | (1ULL<<27);
    __asm__ volatile("msr SCTLR_EL1, %0\n\tisb" :: "r"(ctl) : "memory");
    if (key==0) {
        __asm__ volatile("mrs %0, S3_0_C2_C1_0\n\tmrs %1, S3_0_C2_C1_1" : "=r"(oldlo),"=r"(oldhi));
        __asm__ volatile("msr S3_0_C2_C1_0, %0\n\tmsr S3_0_C2_C1_1, %1" :: "r"(ravyn_shared_pauth_keys[0]),"r"(ravyn_shared_pauth_keys[1]) : "memory");
        __asm__ volatile(".arch_extension pauth\n\tpacia %0, %1" : "+r"(value) : "r"(modifier));
        __asm__ volatile("msr S3_0_C2_C1_0, %0\n\tmsr S3_0_C2_C1_1, %1" :: "r"(oldlo),"r"(oldhi) : "memory");
    } else {
        __asm__ volatile("mrs %0, S3_0_C2_C2_0\n\tmrs %1, S3_0_C2_C2_1" : "=r"(oldlo),"=r"(oldhi));
        __asm__ volatile("msr S3_0_C2_C2_0, %0\n\tmsr S3_0_C2_C2_1, %1" :: "r"(ravyn_shared_pauth_keys[2]),"r"(ravyn_shared_pauth_keys[3]) : "memory");
        __asm__ volatile(".arch_extension pauth\n\tpacda %0, %1" : "+r"(value) : "r"(modifier));
        __asm__ volatile("msr S3_0_C2_C2_0, %0\n\tmsr S3_0_C2_C2_1, %1" :: "r"(oldlo),"r"(oldhi) : "memory");
    }
    __asm__ volatile("msr SCTLR_EL1, %0\n\tisb" :: "r"(oldctl) : "memory");
    ml_set_interrupts_enabled(interrupts);
    *signed_value=value;
    return TRUE;
}
'''+s[pos:]
needle='''    if (ravyn_arm64e_reference_enabled())
        read_random(task->ravyn_user_pauth_keys, sizeof(task->ravyn_user_pauth_keys));''';assert needle in s;s=s.replace(needle,'''    if (ravyn_arm64e_reference_enabled()) {
        ravyn_shared_pauth_initialize();
        read_random(task->ravyn_user_pauth_keys, sizeof(task->ravyn_user_pauth_keys));
        memcpy(task->ravyn_user_pauth_keys,ravyn_shared_pauth_keys,2*sizeof(uint64_t));
        memcpy(task->ravyn_user_pauth_keys+4,ravyn_shared_pauth_keys+2,2*sizeof(uint64_t));
    }''');p.write_text(s);(a/'docs/arm-process-independent-pauth-keys.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)
p=x/'osfmk/vm/vm_shared_region.c';b=a/'build/source-before/vm-shared-region-before-generic-pauth.c';shutil.copy2(p,b);s=p.read_text();needle='''#if defined(HAS_APPLE_PAC)
	if (sr->sr_cpu_type == CPU_TYPE_ARM64 &&''';assert needle in s;s=s.replace(needle,'''#if defined(HAS_APPLE_PAC) || (defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837))
	if (sr->sr_cpu_type == CPU_TYPE_ARM64 &&''')
needle='''#endif /* HAS_APPLE_PAC */
		bool isAuthenticated''';assert needle in s;s=s.replace(needle,'''#elif defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
        uint16_t diversity_data=(uint16_t)(value>>32);
        bool hasAddressDiversity=(value & (1ULL<<48))!=0;
        unsigned int key=(unsigned int)((value>>49)&3);
#endif /* HAS_APPLE_PAC */
		bool isAuthenticated''')
needle='''#endif /* HAS_APPLE_PAC */
		} else {''';assert s.count(needle)==1;s=s.replace(needle,'''#elif defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
            if (si->si_ptrauth) {
                uint64_t discriminator=diversity_data;
                if (hasAddressDiversity) {
                    uintptr_t pageOffset=rebaseLocation-page_content;
                    discriminator=(((uintptr_t)uservaddr+pageOffset)&0x0000ffffffffffffULL)
                        | ((uint64_t)diversity_data<<48);
                }
                extern boolean_t ravyn_sign_shared_cache_ptr(uint64_t,unsigned,uint64_t,uint64_t*);
                if (!ravyn_sign_shared_cache_ptr(value,key,discriminator,&value))
                    return KERN_NOT_SUPPORTED;
            }
#endif /* HAS_APPLE_PAC */
		} else {''');p.write_text(s);(a/'docs/arm-shared-cache-pauth.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)