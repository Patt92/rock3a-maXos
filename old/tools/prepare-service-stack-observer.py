from pathlib import Path
r=Path('/mnt/build/ravynOS')
p=r/'tools/monterey-service-observer.c';s=p.read_text();(r/'build/monterey-service-observer-before-stack.c').write_text(s)
old='if(child==0) { setpgid(0,0); execl(path,path,one,two,(char*)NULL); perror(path); _exit(127); }'
new='if(child==0) { setpgid(0,0); if(two[0]) execl(path,path,one,two,(char*)NULL); else execl(path,path,one,(char*)NULL); perror(path); _exit(127); }'
assert old in s;s=s.replace(old,new)
old='    run("/bin/ps","-axo","pid,ppid,state,comm");'
assert old in s;s=s.replace(old,old+'\n#ifdef SERVICE_STACK_DIAGNOSTIC\n    run("/cores/service-stack-probe","1","");\n#endif')
p.write_text(s)
p=r/'tools/build-monterey-service-observer.py';s=p.read_text();(r/'build/build-monterey-service-observer-before-stack.py').write_text(s)
s=s.replace("p.add_argument('--proc-probe',type=Path);","p.add_argument('--proc-probe',type=Path);p.add_argument('--stack-probe',type=Path);")
s=s.replace('subprocess.run(cmd,env=env,check=True)',"if a.stack_probe:cmd.insert(1,'-DSERVICE_STACK_DIAGNOSTIC=1')\nsubprocess.run(cmd,env=env,check=True)")
s=s.replace('if a.proc_probe:files.append(a.proc_probe)','if a.proc_probe:files.append(a.proc_probe)\nif a.stack_probe:files.append(a.stack_probe)')
p.write_text(s)
compile(s,str(p),'exec')
