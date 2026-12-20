from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';x=r/'src/ravynos/Kernel/xnu';p=x/'bsd/kern/mach_loader.c';b=a/'build/source-before/mach-loader-before-arm-dyld-trace.c';shutil.copy2(p,b);s=p.read_text();start=s.index('\nload_dylinker(\n',s.index('\nload_dylinker(\n')+1);pos=s.index('\t\tresult->dynlinker = TRUE;',start);s=s[:pos]+'''#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
        int trace_arm_dyld=0;
        if (PE_parse_boot_argn("ravyn_user_fault", &trace_arm_dyld, sizeof(trace_arm_dyld)) && trace_arm_dyld)
            printf("RAVYN ARM DYLD MAP: header=0x%llx entry=0x%llx slide=0x%llx\\n",
                myresult->mach_header, myresult->entry_point, slide);
#endif
'''+s[pos:];p.write_text(s);(a/'docs/arm-dyld-map-trace.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)
p=x/'osfmk/arm64/sleh.c';s=p.read_text();needle='''        kprintf("RAVYN ARM USER ABORT:''';pos=s.index(needle);s=s[:pos]+'''        uint64_t sctlr;
        __asm__ volatile("mrs %0, SCTLR_EL1" : "=r"(sctlr));
        kprintf("RAVYN ARM USER CONTROL: sctlr=0x%llx\\n", sctlr);
'''+s[pos:];p.write_text(s)