from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';p=r/'src/ravynos/Kernel/xnu/osfmk/arm64/copyio.c';before=a/'build/source-before/copyio-before-runtime-pan.c';shutil.copy2(p,before);s=p.read_text();needle='static inline void\nuser_access_enable(void)';assert s.count(needle)==1;s=s.replace(needle,'''#if defined(ARM64_BOARD_CONFIG_BCM2837) && !__ARM_PAN_AVAILABLE__
/* This image also runs on A53, which lacks PAN. A76 implements PAN and
 * exception entry enables it even though the legacy board config predates it.
 * Detect the architectural feature before touching the PAN system register. */
static inline boolean_t ravyn_cpu_has_pan(void)
{
    uint64_t features;
    __asm__ volatile("mrs %0, ID_AA64MMFR1_EL1" : "=r"(features));
    return ((features >> 20) & 0xf) != 0;
}
#endif

'''+needle)
s=s.replace('''	__builtin_arm_wsr("pan", 0);
#endif''','''	__builtin_arm_wsr("pan", 0);
#elif defined(ARM64_BOARD_CONFIG_BCM2837)
    if (ravyn_cpu_has_pan()) {
        uint64_t pan;
        __asm__ volatile("mrs %0, S3_0_C4_C2_3" : "=r"(pan));
        assert(pan != 0);
        __asm__ volatile("msr S3_0_C4_C2_3, %0" :: "r"((uint64_t)0) : "memory");
    }
#endif''')
s=s.replace('''	__builtin_arm_wsr("pan", 1);
#endif''','''	__builtin_arm_wsr("pan", 1);
#elif defined(ARM64_BOARD_CONFIG_BCM2837)
    if (ravyn_cpu_has_pan())
        __asm__ volatile("msr S3_0_C4_C2_3, %0" :: "r"((uint64_t)(1ULL << 22)) : "memory");
#endif''')
p.write_text(s);(a/'docs/arm-runtime-pan-copyio.patch').write_text(subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True).stdout)