from pathlib import Path
import ast,difflib,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=r/'src/ravynos/Kernel/xnu/osfmk/i386/trap.c';t=p.read_text()
backup=r/'build/trap-before-user-fault-callers-20261024.c';assert not backup.exists();shutil.copy2(p,backup)
marker='''				    prot, err);
			}
'''
assert t.count(marker)==1
addition='''				    prot, err);
				if (is_saved_state64(saved_state)) {
					x86_saved_state64_t *regs = saved_state64(saved_state);
					uint64_t frame = regs->rbp;
					printf("RAVYN-USER-FAULT-ARGS pid=%d rdi=0x%llx rsi=0x%llx rbp=0x%llx rsp=0x%llx\\n",
					    proc_selfpid(), regs->rdi, regs->rsi, frame, regs->isf.rsp);
					for (int index = 0; index < 16; index++) {
						uint64_t pair[2];
						if (frame < regs->isf.rsp || frame >= 0x0000800000000000ULL || (frame & 7)) {
							break;
						}
						int error = copyin((user_addr_t)frame, pair, sizeof(pair));
						if (error) {
							printf("RAVYN-USER-FAULT-FRAME pid=%d index=%d copy_error=%d\\n", proc_selfpid(), index, error);
							break;
						}
						printf("RAVYN-USER-FAULT-FRAME pid=%d index=%d pc=0x%llx\\n", proc_selfpid(), index, pair[1]);
						if (pair[0] <= frame || pair[0] - frame > 0x100000) {
							break;
						}
						frame = pair[0];
					}
				}
			}
'''
t=t.replace(marker,addition);p.write_text(t)
original=(r/'build/trap-before-user-fault-trace-20261023.c').read_text()
patch=''.join(difflib.unified_diff(original.splitlines(True),t.splitlines(True),fromfile='a/Kernel/xnu/osfmk/i386/trap.c',tofile='b/Kernel/xnu/osfmk/i386/trap.c'))
for base in [r,w]:(base/'patches/monterey-user-fault-callers-20261024.patch').write_text(patch)
factory=r/'tools/create-monterey-iosurface302-session-20261023-l.py';f=factory.read_text();marker="p.add_argument('--windowserver-safe-mode',action='store_true')"
assert f.count(marker)==1
f=f.replace(marker,marker+"\np.add_argument('--parent-profile')")
marker="prep=prep.replace('VNC_PORT = 6005','VNC_PORT = '+str(options.vnc_port))"
assert f.count(marker)==1
f=f.replace(marker,marker+"\nif options.parent_profile:\n assert all(c.isalnum() or c in '-_' for c in options.parent_profile)\n prep=prep.replace(\"SOURCE_NAME = 'monterey-stackshot-session-20261023-j'\",\"SOURCE_NAME = '\"+options.parent_profile+\"'\")")
ast.parse(f);factory.write_text(f);shutil.copy2(factory,w/'tools'/factory.name)
shutil.copy2(w/'tools/add-user-fault-callers-20261024.py',r/'tools/add-user-fault-callers-20261024.py')
print('Opt-in user-fault trace now records checked copyin frame pointers and call arguments.')
