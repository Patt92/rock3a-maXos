from pathlib import Path
import difflib,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=r/'src/ravynos/Kernel/xnu/osfmk/i386/trap.c'
t=p.read_text();assert 'RAVYN-USER-FAULT' not in t
backup=r/'build/trap-before-user-fault-trace-20261023.c';assert not backup.exists();shutil.copy2(p,backup)
t2=t.replace('#include <sys/kdebug.h>','#include <sys/kdebug.h>\n#include <sys/proc.h>',1)
marker='\t\t/* PAL debug hook (empty on x86) */\n'
assert t2.count(marker)==1
addition='''		/* Opt-in observation only: preserve the actual failed vm_fault result
		 * before exception handlers can obscure the first failing boundary. */
		int ravyn_faulttrace = 0;
		if (PE_parse_boot_argn("ravyn_faulttrace", &ravyn_faulttrace,
		    sizeof(ravyn_faulttrace)) && ravyn_faulttrace) {
			char fault_name[32] = {0};
			proc_selfname(fault_name, sizeof(fault_name));
			if (ravyn_faulttrace > 1 || !strcmp(fault_name, "WindowServer")) {
				printf("RAVYN-USER-FAULT pid=%d name=%s kr=%d addr=0x%llx rip=0x%llx prot=0x%x err=0x%x\\n",
				    proc_selfpid(), fault_name, kret,
				    (unsigned long long)vaddr, (unsigned long long)rip,
				    prot, err);
			}
		}

'''
t2=t2.replace(marker,addition+marker,1);p.write_text(t2)
patch=''.join(difflib.unified_diff(t.splitlines(True),t2.splitlines(True),fromfile='a/Kernel/xnu/osfmk/i386/trap.c',tofile='b/Kernel/xnu/osfmk/i386/trap.c'))
out=r/'patches/monterey-user-fault-trace-20261023.patch';out.write_text(patch);shutil.copy2(out,w/'patches'/out.name)
# Restored snapshots preserve their old timestamps. Force the build to discard
# CPU objects from the rejected SSE2 experiment without changing source bytes.
for name in ['cpuid.c','fpu.c']:(p.parent/name).touch()
report={'patch_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'boot_arg':'ravyn_faulttrace=1','behavior':'Log failed WindowServer user vm_fault before exception dispatch. No memory/protection/CPU policy changes.'}
for base in [r,w]:(base/'logs/monterey-user-fault-trace-20261023-source.json').write_text(json.dumps(report,indent=2)+'\n')
factory=r/'tools/create-monterey-iosurface302-session-20261023-l.py';f=factory.read_text()
f=f.replace("p.add_argument('--sse2-test',action='store_true')", "p.add_argument('--sse2-test',action='store_true')\np.add_argument('--windowserver-safe-mode',action='store_true')")
marker="install=install.replace('for c in commands: command(c,60)',extra+'for c in commands: command(c,60)')"
assert f.count(marker)==1
extra="""if options.windowserver_safe_mode:
 extra+=\"commands.extend([\"+repr('cp -p /System/Library/LaunchDaemons/com.apple.WindowServer.plist /System/Volumes/Data/cores/WindowServer.before-process-safe-mode.plist')+\",\"+repr('plutil -insert ProgramArguments.2 -string -x /System/Library/LaunchDaemons/com.apple.WindowServer.plist')+\",\"+repr('plutil -lint /System/Library/LaunchDaemons/com.apple.WindowServer.plist')+\",\"+repr('plutil -extract ProgramArguments json -o - /System/Library/LaunchDaemons/com.apple.WindowServer.plist')+\",\"+repr('/usr/sbin/sysctl kern.safeboot hw.optional.avx1_0 hw.optional.avx2_0')+\",'sync'])\\n\"
"""
f=f.replace(marker,extra+marker);factory.write_text(f);shutil.copy2(factory,w/'tools'/factory.name)
shutil.copy2(w/'tools/add-user-fault-trace-20261023.py',r/'tools/add-user-fault-trace-20261023.py')
print(json.dumps(report,indent=2))
