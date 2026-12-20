from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
s=(r/'tools/exception-protected-native-probe.c').read_text();s=s.replace('int fds[2];if(pipe(fds))','int fds[2],go[2];if(pipe(fds) || pipe(go))')
s=s.replace('  close(fds[0]);alarm(15);\n  kr=task_set_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,x86_EXCEPTION_STATE64);\n  if(kr)_exit(91);','  close(fds[0]);close(go[1]);alarm(15);')
s=s.replace('close(fds[1]);\n  *(volatile','close(fds[1]);\n  char release=0;if(read(go[0],&release,1)!=1)_exit(91);close(go[0]);\n  *(volatile')
s=s.replace(' close(fds[1]);check("fork_child"',' close(fds[1]);close(go[0]);check("fork_child"')
needle=' union {struct request m;unsigned char bytes[1024];} msg={0};';assert s.count(needle)==1
extra=''' /* Mach names are local to a task and are not inherited by fork. */
 task_t child_task=MACH_PORT_NULL;
 kr=task_for_pid(mach_task_self(),child,&child_task);check("child_control_for_handler_install",kr==0,kr);
 if(!kr)kr=task_set_exception_ports(child_task,EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,x86_EXCEPTION_STATE64);
 check("parent_installs_real_child_endpoint",kr==0,kr);
 if(MACH_PORT_VALID(child_task))mach_port_deallocate(mach_task_self(),child_task);
 char release=1;if(!kr)(void)write(go[1],&release,1);close(go[1]);
'''
s=s.replace(needle,extra+needle);p=Path('tools/exception-protected-native-probe-v2.c');assert not (r/p).exists();(r/p).write_text(s);shutil.copy2(r/p,w/p)
