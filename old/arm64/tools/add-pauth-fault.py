from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';p=r/'src/ravynos/Kernel/xnu/osfmk/arm64/sleh.c';b=a/'build/source-before/sleh-before-pauth-fault.c';shutil.copy2(p,b);s=p.read_text();needle='\tcase ESR_EC_DABORT_EL0:\n';assert s.count(needle)==1;s=s.replace(needle,'''#if defined(ARM64_BOARD_CONFIG_BCM2837)
    case 0x1c: { /* FEAT_FPAC: failed pointer authentication. */
        if (!is_saved_state64(state) || !PSR64_IS_USER(get_saved_state_cpsr(state)))
            panic_with_thread_kernel_state("Kernel pointer authentication failure", state);
        mach_exception_data_type_t codes[2] = {
            KERN_PROTECTION_FAILURE, get_saved_state_pc(state)
        };
        exception_triage(EXC_BAD_ACCESS, codes, 2);
        __builtin_unreachable();
    }
#endif
'''+needle);p.write_text(s);(a/'docs/arm-pauth-fault.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)
p=a/'tools/prepare-pi3-kernel.py';s=p.read_text().replace("choices=['max']","choices=['max','cortex-a78ae']").replace("assert a.reference_cpu=='max'","assert a.reference_cpu is not None").replace("m['cpu_override']='max,sve=off,sme=off'","m['cpu_override']='max,sve=off,sme=off' if a.reference_cpu=='max' else a.reference_cpu").replace("m['cpu']='QEMU max reference CPU; NOT Cortex-A76 or Pi5 CPU acceptance'","m['cpu']='QEMU '+a.reference_cpu+' reference CPU; NOT Cortex-A76 or Pi5 CPU acceptance'");p.write_text(s)