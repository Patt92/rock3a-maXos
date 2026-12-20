from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64'
p=a/'tools/build-pthread-runtime.py';s=p.read_text().replace("'-Dpthread_kern=ravyn_pthread_callbacks'", "'-Dpthread_kern=ravyn_pthread_callbacks','-Dcurrent_uthread=ravyn_pthread_current_uthread'")
s=s.replace("['kern_init','kern_support','kern_synch']", "['kern_init','kern_support','kern_synch','pthread-static-start']").replace("str(src/(name+'.c'))", "str((r/'arm64/tools' if name=='pthread-static-start' else src)/(name+'.c'))")
p.write_text(s)
p=r/'src/ravynos/Kernel/xnu/libsa/bootstrap.cpp';old=a/'build/source-before/bootstrap-before-static-pthread.cpp';assert not old.exists();shutil.copy2(p,old);s=p.read_text();needle='void\nKLDBootstrap::loadKernelExternalComponents(void)\n{';assert s.count(needle)==1
s=s.replace(needle,'''#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
extern "C" int ravyn_pthread_component_start(void);
#endif

'''+needle+'''
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
    /* This board links the actual pthread KEC into the kernel. Register it
     * at the normal external-component phase, before BSD initialization. */
    if (ravyn_pthread_component_start() != 0)
        panic("Unable to initialize static ARM pthread component");
#endif
''');p.write_text(s);d=subprocess.run(['diff','-u',str(old),str(p)],capture_output=True,text=True);(a/'docs/arm-static-pthread-start.patch').write_text(d.stdout)
p=a/'tools/build-kernel.py';s=p.read_text();needle='str(root/"arm64/build/runtime/cxa/libcxa_kernel.a")';assert s.count(needle)==1;s=s.replace(needle,needle+'+" "+str(root/"arm64/build/runtime/pthread/libpthread_kernel.a")');p.write_text(s)