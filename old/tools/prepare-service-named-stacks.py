from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');s=r/'tools/service-stack-probe.c';w=r/'build/service-stack-probe'
shutil.copy2(s,w/'service-stack-probe-v2.c');shutil.copy2(w/'service-stack-probe',w/'service-stack-probe-v2')
shutil.copy2(r/'logs/service-stack-probe-build.json',w/'service-stack-probe-v2-build.json')
text=s.read_text();point=text.index('int main(int argc,char **argv)')
helper=r'''
static int find_named_process(const char *name) {
    FILE *stream=popen("/bin/ps -axo pid=,comm=","r");
    if(!stream) { perror("STACKPROBE_PS"); return -1; }
    char line[4096]; int found=-1; unsigned lines=0;
    while(lines++<1024 && fgets(line,sizeof(line),stream)) {
        char *end=NULL;errno=0;long pid=strtol(line,&end,10);
        if(errno || end==line || pid<=0 || pid>INT_MAX) continue;
        while(*end==' ' || *end=='\t') ++end;
        size_t n=strlen(end);while(n && (end[n-1]=='\n'||end[n-1]=='\r'||end[n-1]==' ')) end[--n]=0;
        char *base=strrchr(end,'/');base=base?base+1:end;
        if(strcmp(base,name)==0) {
            found=(int)pid;printf("STACKPROBE_NAME name=%s pid=%d path=%s\n",name,found,end);break;
        }
    }
    int status=pclose(stream);
    printf("STACKPROBE_NAME_SCAN lines=%u ps_status=%d found=%d\n",lines,status,found);
    return found;
}
'''
text=text[:point]+helper+text[point:]
text=text.replace('if(argc>2) { fprintf(stderr,"usage: %s [pid]\\n",argv[0]); return 2; }','if(argc>3 || (argc==3 && strcmp(argv[1],"--name"))) { fprintf(stderr,"usage: %s [pid | --name basename]\\n",argv[0]); return 2; }')
old='    alarm(10);\n    printf("STACKPROBE_BEGIN'
new='    alarm(10);\n    if(argc==3) { pid=find_named_process(argv[2]); if(pid<0) { alarm(0);return 5; } }\n    printf("STACKPROBE_BEGIN'
assert old in text;text=text.replace(old,new)
s.write_text(text)
p=r/'tools/monterey-service-observer.c';text=p.read_text();(r/'build/monterey-service-observer-before-query-stack.c').write_text(text)
text=text.replace('#include <stdlib.h>','#include <stdlib.h>\n#include <string.h>')
old='        usleep(100000);'
new='''#ifdef SERVICE_QUERY_STACK_DIAGNOSTIC
        if(i==20 && strcmp(path,"/bin/launchctl")==0 && strcmp(two,"system/com.apple.powerd")==0) {
            char argument[32];snprintf(argument,sizeof(argument),"%d",child);
            puts("OBSERVER_QUERY_STACK_DIAGNOSTIC extra_bound_seconds=5");
            run("/cores/service-stack-probe",argument,"");
        }
#endif
        usleep(100000);'''
assert old in text;text=text.replace(old,new)
old='    run("/cores/service-stack-probe","1","");'
new=old+'\n    run("/cores/service-stack-probe","--name","mds");\n    run("/cores/service-stack-probe","--name","powerd");'
assert old in text;text=text.replace(old,new);p.write_text(text)
p=r/'tools/build-monterey-service-observer.py';text=p.read_text()
old="p.add_argument('--stack-probe',type=Path);";assert old in text;text=text.replace(old,old+"p.add_argument('--query-stacks',action='store_true');")
text=text.replace("if a.stack_probe:cmd.insert(1,'-DSERVICE_STACK_DIAGNOSTIC=1')","if a.stack_probe:cmd.insert(1,'-DSERVICE_STACK_DIAGNOSTIC=1')\nif a.query_stacks:cmd.insert(1,'-DSERVICE_QUERY_STACK_DIAGNOSTIC=1')")
p.write_text(text);compile(text,str(p),'exec')
