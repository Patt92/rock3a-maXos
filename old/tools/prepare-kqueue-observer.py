from pathlib import Path
r=Path('/mnt/build/ravynOS')
p=r/'tools/monterey-service-observer.c';s=p.read_text();(r/'build/monterey-service-observer-before-kqueue.c').write_text(s)
key='    run("/bin/ps","-axo","pid,ppid,state,comm");'
assert key in s;s=s.replace(key,key+'\n#ifdef SERVICE_KQUEUE_DIAGNOSTIC\n    run("/cores/kqueue-probe","1","");\n#endif')
p.write_text(s)
p=r/'tools/build-monterey-service-observer.py';s=p.read_text()
key="p.add_argument('--query-stacks',action='store_true');";assert key in s;s=s.replace(key,key+"p.add_argument('--kqueue-probe',type=Path);")
s=s.replace("if a.query_stacks:cmd.insert(1,'-DSERVICE_QUERY_STACK_DIAGNOSTIC=1')","if a.query_stacks:cmd.insert(1,'-DSERVICE_QUERY_STACK_DIAGNOSTIC=1')\nif a.kqueue_probe:cmd.insert(1,'-DSERVICE_KQUEUE_DIAGNOSTIC=1')")
s=s.replace('files.extend(a.extra)','files.extend(a.extra)\nif a.kqueue_probe:files.append(a.kqueue_probe)')
p.write_text(s);compile(s,str(p),'exec')
