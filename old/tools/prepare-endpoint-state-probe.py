from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/service-stack-probe.c';w=r/'build/service-stack-probe'
for a,b in [(p,w/'service-stack-probe-v6.c'),(w/'service-stack-probe',w/'service-stack-probe-v6'),(r/'logs/service-stack-probe-build.json',w/'service-stack-probe-v6-build.json')]:shutil.copy2(a,b)
s=p.read_text();pos=s.index('static void print_receive_queues(')
fn=r'''
/* Field offsets derived from exact launchd21H1320 x86_64 shipped code,
 * hash f1d24e4b3426c1982c803a0ac75c94d5f1d546ec2b241651f765a0270940120c.
 * Constructor trace supplies existing endpoint addresses. Snapshot only. */
static void print_endpoint_states(task_t task) {
    const size_t capacity=65536;char *text=calloc(1,capacity+1);
    if(!text) return;
    errno=0;long bytes=syscall(336,4,0,0,(uint64_t)0,text,(int)capacity);
    printf("STACKPROBE_ENDPOINT_MSGBUF bytes=%ld errno=%d max=%zu\n",bytes,errno,capacity);
    if(bytes<=0 || (size_t)bytes>capacity) {free(text);return;}
    text[bytes]=0;char *save=NULL;unsigned examined=0,matched=0;
    for(char *line=strtok_r(text,"\n",&save);line&&examined<512;line=strtok_r(NULL,"\n",&save)) {
        char *start=strstr(line,"RAVYN-PORT-CONSTRUCT ");if(!start)continue;++examined;
        int index=0,error=0;unsigned port=0,flags=0,limit=0,domain=0;
        unsigned long long guard=0;char name[256]={0};
        int fields=sscanf(start,"RAVYN-PORT-CONSTRUCT index=%d port=0x%x flags=0x%x guard=0x%llx qlimit=%u metadata_error=%d domain=%u service=%255[^\n]",&index,&port,&flags,&guard,&limit,&error,&domain,name);
        if(fields!=8 || error || domain!=1 || !(flags&0x400))continue;
        if(strcmp(name,"com.apple.logd")&&strcmp(name,"com.apple.system.notification_center")&&strcmp(name,"com.apple.cfprefsd.daemon"))continue;
        uint64_t words[8]={0};kern_return_t kr=read_remote(task,(uint64_t)guard+0x58,words,sizeof(words));
        uint16_t state=0;memcpy(&state,&words[6],sizeof(state));char prefix[9]={0};memcpy(prefix,&words[7],8);
        printf("STACKPROBE_ENDPOINT service=%s port=0x%x endpoint=0x%llx kr=%d owner=0x%llx port_object=0x%llx receive_source=0x%llx flags=0x%x watch_predicate=%d name_prefix=%s live_snapshot=1\n",
            name,port,guard,kr,(unsigned long long)words[0],(unsigned long long)words[1],(unsigned long long)words[3],state,(state&0x402)==2,prefix);
        ++matched;
    }
    printf("STACKPROBE_ENDPOINT_SUMMARY traces_examined=%u targets=%u bounded=1\n",examined,matched);free(text);
}
'''
s=s[:pos]+fn+s[pos:]
s=s.replace('    print_images(task);','    print_images(task);\n    if(pid==1) print_endpoint_states(task);')
p.write_text(s)
p=r/'tools/build-service-stack-probe.py';s=p.read_text().replace('16threads/8frames','16threads/16frames');p.write_text(s)
