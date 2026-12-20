from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';p=r/'src/ravynos/Kernel/xnu/osfmk/arm/arm_init.c';before=a/'build/source-before/arm_init-before-runtime-pan.c';shutil.copy2(p,before);s=p.read_text();needle='''#if __ARM_PAN_AVAILABLE__
	__builtin_arm_wsr("pan", 1);
#endif''';assert s.count(needle)==3;s=s.replace(needle,'''#if __ARM_PAN_AVAILABLE__
	__builtin_arm_wsr("pan", 1);
#elif defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
    /* One image supports A53 without PAN and A76 with architectural PAN. */
    uint64_t ravyn_mmfr1;
    __asm__ volatile("mrs %0, ID_AA64MMFR1_EL1" : "=r"(ravyn_mmfr1));
    if (((ravyn_mmfr1 >> 20) & 0xf) != 0)
        __asm__ volatile("msr S3_0_C4_C2_3, %0" :: "r"((uint64_t)(1ULL << 22)) : "memory");
#endif''');p.write_text(s);(a/'docs/arm-runtime-pan-init.patch').write_text(subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True).stdout)