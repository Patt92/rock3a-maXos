from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';x=r/'src/ravynos/Kernel/xnu'
p=x/'osfmk/arm/pmap.c';b=a/'build/source-before/pmap-before-zero-pa-remove.c';shutil.copy2(p,b);s=p.read_text();start=s.index('pmap_remove_range_options(');pos=s.index('\t\t\tpa = pte_to_pa(spte);',start);s=s[:pos]+'''            /* Empty/compressed entries do not name a physical mapping.
             * On low-DDR boards PA 0 is valid, so pa_valid(0) cannot serve
             * as an implicit invalid-PTE check. Keep all PV assertions. */
            if ((spte & ARM_PTE_TYPE_VALID) != ARM_PTE_TYPE)
                break;
'''+s[pos:];p.write_text(s);(a/'docs/arm-pmap-zero-pa-remove.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)
p=x/'osfmk/arm64/sleh.c';b=a/'build/source-before/sleh-before-user-abort-trace.c';shutil.copy2(p,b);s=p.read_text();start=s.index('static void\nhandle_user_abort(');pos=s.index('\texception_triage(exc, codes, numcodes);',start);s=s[:pos]+'''#if defined(ARM64_BOARD_CONFIG_BCM2837)
    int trace_user_fault = 0;
    if (PE_parse_boot_argn("ravyn_user_fault", &trace_user_fault, sizeof(trace_user_fault)) && trace_user_fault) {
        kprintf("RAVYN ARM USER ABORT: pid=%d pc=0x%llx lr=0x%llx far=0x%llx esr=0x%x code=%lld\\n",
            proc_selfpid(), (uint64_t)get_saved_state_pc(state),
            (uint64_t)get_saved_state_lr(state), (uint64_t)fault_addr, esr, codes[0]);
        for (unsigned int reg=0; reg<10; reg++)
            kprintf("RAVYN ARM USER REG: x%u=0x%llx\\n", reg, (uint64_t)get_saved_state_reg(state,reg));
    }
#endif
'''+s[pos:];p.write_text(s);(a/'docs/arm-user-abort-trace.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)
p=a/'tools/prepare-pi3-kernel.py';s=p.read_text().replace("b' ravyn_arm64e=1'", "b' ravyn_arm64e=1 ravyn_user_fault=1'");p.write_text(s)