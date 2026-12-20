from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/service-stack-probe.c';w=r/'build/service-stack-probe'
shutil.copy2(p,w/'service-stack-probe-v3.c');shutil.copy2(w/'service-stack-probe',w/'service-stack-probe-v3')
shutil.copy2(r/'logs/service-stack-probe-build.json',w/'service-stack-probe-v3-build.json')
s=p.read_text();pos=s.index('static void print_thread(')
fn=r'''
static void print_receive_queues(task_t task) {
    mach_port_name_array_t names=NULL;mach_port_type_array_t types=NULL;
    mach_msg_type_number_t nn=0,nt=0;
    kern_return_t kr=mach_port_names(task,&names,&nn,&types,&nt);
    printf("STACKPROBE_PORT_NAMES kr=%d names=%u types=%u max_examined=256\n",kr,nn,nt);
    if(kr!=KERN_SUCCESS) return;
    unsigned count=nn<nt?nn:nt;unsigned limit=count<256?count:256;
    unsigned receivers=0,nonempty=0,errors=0;
    for(unsigned i=0;i<limit;i++) if(types[i]&MACH_PORT_TYPE_RECEIVE) {
        ++receivers;mach_port_status_t st;memset(&st,0,sizeof(st));
        mach_msg_type_number_t n=MACH_PORT_RECEIVE_STATUS_COUNT;
        kr=mach_port_get_attributes(task,names[i],MACH_PORT_RECEIVE_STATUS,(mach_port_info_t)&st,&n);
        if(kr!=KERN_SUCCESS) ++errors;else if(st.mps_msgcount) ++nonempty;
        printf("STACKPROBE_QUEUE name=0x%x type=0x%x kr=%d qlimit=%u messages=%u seqno=%u psets=%u mscount=%u sendonce=%u sendrights=%d flags=0x%x live_snapshot=1\n",
            names[i],types[i],kr,st.mps_qlimit,st.mps_msgcount,st.mps_seqno,st.mps_pset,st.mps_mscount,st.mps_sorights,st.mps_srights,st.mps_flags);
    }
    printf("STACKPROBE_QUEUE_SUMMARY examined=%u receivers=%u nonempty=%u errors=%u truncated=%d\n",limit,receivers,nonempty,errors,count>limit);
    if(names&&nn) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)names,(vm_size_t)nn*sizeof(*names));
    if(types&&nt) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)types,(vm_size_t)nt*sizeof(*types));
}
'''
s=s[:pos]+fn+s[pos:]
old='    if(kr!=KERN_SUCCESS) return;\n    uint64_t frame=state.__rbp, floor=state.__rsp;'
new=r'''    if(kr!=KERN_SUCCESS) return;
    if(state.__rax==UINT64_C(0x0100001f) && user_address(state.__rdi)) {
        mach_msg_header_t h;memset(&h,0,sizeof(h));
        kern_return_t hr=read_remote(task,state.__rdi,&h,sizeof(h));
        mach_port_type_t remote_type=0,local_type=0;
        kern_return_t rk=hr==KERN_SUCCESS?mach_port_type(task,h.msgh_remote_port,&remote_type):hr;
        kern_return_t lk=hr==KERN_SUCCESS?mach_port_type(task,h.msgh_local_port,&local_type):hr;
        printf("STACKPROBE_MACHMSG index=%u header_kr=%d options=0x%llx bits=0x%x size=%u remote=0x%x local=0x%x voucher=0x%x id=%d remote_type_kr=%d remote_type=0x%x local_type_kr=%d local_type=0x%x live_snapshot=1\n",
            index,hr,(unsigned long long)state.__rsi,h.msgh_bits,h.msgh_size,h.msgh_remote_port,h.msgh_local_port,h.msgh_voucher_port,h.msgh_id,rk,remote_type,lk,local_type);
    }
    uint64_t frame=state.__rbp, floor=state.__rsp;'''
assert old in s;s=s.replace(old,new)
s=s.replace('    print_images(task);\n    thread_act_array_t','    print_images(task);\n    print_receive_queues(task);\n    thread_act_array_t')
p.write_text(s)
p=r/'tools/monterey-service-observer.c';s=p.read_text()
old='    run("/cores/service-stack-probe","--name","powerd");'
assert old in s;s=s.replace(old,old+'\n    run("/cores/service-stack-probe","--name","logd");')
p.write_text(s)
