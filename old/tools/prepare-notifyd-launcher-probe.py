from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/service-stack-probe.c';w=r/'build/service-stack-probe'
for a,b in [(p,w/'service-stack-probe-v5.c'),(w/'service-stack-probe',w/'service-stack-probe-v5'),(r/'logs/service-stack-probe-build.json',w/'service-stack-probe-v5-build.json')]:shutil.copy2(a,b)
s=p.read_text().replace('#define MAX_FRAMES 8U','#define MAX_FRAMES 16U')
s=s.replace('find_named_process(const char *name)', 'find_named_process(const char *name,int match_label)')
s=s.replace('popen("/bin/ps -axo pid=,comm=","r")','popen(match_label?"/bin/ps -wwaxo pid=,command=":"/bin/ps -axo pid=,comm=","r")')
s=s.replace('if(strcmp(base,name)==0) {','if((!match_label && strcmp(base,name)==0) || (match_label && strncmp(base,"xpcproxy ",9)==0 && strstr(base+9,name))) {')
s=s.replace('(argc==3 && strcmp(argv[1],"--name"))','(argc==3 && strcmp(argv[1],"--name") && strcmp(argv[1],"--label"))')
s=s.replace('[pid | --name basename]','[pid | --name basename | --label xpcproxy-label]')
s=s.replace('pid=find_named_process(argv[2]);','pid=find_named_process(argv[2],strcmp(argv[1],"--label")==0);')
p.write_text(s)
p=r/'tools/monterey-service-observer.c';s=p.read_text()
key='    run("/bin/ps","-axo","pid,ppid,state,comm");';assert key in s
s=s.replace(key,key+'\n    run("/bin/ps","-wwaxo","pid,ppid,state,command");')
key='    run("/cores/service-stack-probe","--name","logd");';assert key in s
s=s.replace(key,key+'\n    run("/cores/service-stack-probe","--label","com.apple.notifyd");')
p.write_text(s)
