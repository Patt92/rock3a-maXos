from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");s=r/"tools/service-stack-probe.c";w=r/"build/service-stack-probe"
for p in (s,w/"service-stack-probe",r/"logs/service-stack-probe-build.json"):shutil.copy2(p,w/(p.name+".v9"))
t=s.read_text().replace("static void print_images(task_t task) {","static uint64_t observed_main_base;\nstatic void print_images(task_t task) {")
t=t.replace('printf("STACKPROBE_MAIN_IMAGE index=', 'observed_main_base=image.base;\n            printf("STACKPROBE_MAIN_IMAGE index=',1)
needle="static void print_endpoint_states(task_t task) {"
assert needle in t
addition=r"""
static void print_launchd_log_queue(task_t task) {
    if(!user_address(observed_main_base))return;
    uint64_t head=0;uint32_t count=0;
    kern_return_t a=read_remote(task,observed_main_base+0x66870,&head,sizeof(head));
    kern_return_t b=read_remote(task,observed_main_base+0x676e0,&count,sizeof(count));
    printf("STACKPROBE_LAUNCHD_LOG_QUEUE head_kr=%d count_kr=%d count=%u head=0x%llx inferred_layout=launchd21H1320 live_snapshot=1\n",a,b,count,(unsigned long long)head);
    unsigned seen=0,matched=0;
    while(a==KERN_SUCCESS && user_address(head) && seen<10000) {
        uint64_t record[10]={0};
        a=read_remote(task,head,record,sizeof(record));if(a!=KERN_SUCCESS)break;
        char label[256]={0},message[1024]={0};
        kern_return_t l=read_remote(task,record[2],label,sizeof(label)-1);
        int match=l==KERN_SUCCESS&&(strstr(label,"notifyd")||strstr(label,"logd"));
        if(match) {
            kern_return_t m=read_remote(task,record[5],message,sizeof(message)-1);
            for(unsigned k=0;message[k];k++)if(message[k]=='\n'||message[k]=='\r')message[k]=' ';
            printf("STACKPROBE_LAUNCHD_LOG index=%u label_kr=%d label=%s msg_kr=%d level=%u message=%s\n",seen,l,label,m,(unsigned)(record[1]&0xffffffff),message);matched++;
        }
        seen++;
        if(record[9]==head)break;
        head=record[9];
    }
    printf("STACKPROBE_LAUNCHD_LOG_SUMMARY examined=%u matched=%u next=0x%llx kr=%d bounded=1 live_snapshot=1\n",seen,matched,(unsigned long long)head,a);
}
"""
t=t.replace(needle,addition+"\n"+needle)
t=t.replace("if(pid==1) print_endpoint_states(task);","if(pid==1) { print_endpoint_states(task);print_launchd_log_queue(task); }")
s.write_text(t)
p=r/"tools/monterey-service-observer.c";shutil.copy2(p,r/"build/monterey-service-observer-before-native-logread.c")
t=p.read_text().replace('    puts("RAVYN_SERVICE_OBSERVER_END");','    run("/usr/bin/tail","-200","/private/var/log/com.apple.xpc.launchd/launchd.log");\n    puts("RAVYN_SERVICE_OBSERVER_END");')
p.write_text(t)
