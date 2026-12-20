from pathlib import Path
import shutil
w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');r=Path('/mnt/build/ravynOS')
s=(w/'tools/windowserver-construct-watch.c').read_text()
s=s.replace('/* Execution-breakpoint diagnostic at genuine WindowServer mach_port_construct return.\n * Observe its global event-system assignment and the subsequent clearing of\n * its notification-set field. Preserve original exception ports/debug state.\n */','/* Observe the native task_name_for_pid syscall return in genuine securityd.\n * Hardware breakpoint only; preserve exception ports and debug registers. */')
s=s.replace('#include <mach/mach.h>','#include <dlfcn.h>\n#include <mach/mach.h>')
s=s.replace('/System/Library/PrivateFrameworks/SkyLight.framework/Versions/A/Resources/WindowServer','/usr/sbin/securityd').replace('HID_WATCH','SECURITY_WATCH')
old='uint64_t global=slide+0x7ff8055d2c45ULL;'
new='''unsigned char *entry=dlsym(RTLD_DEFAULT,"task_name_for_pid");
    uint64_t global=0;
    if(entry) {
        printf("SECURITY_WATCH task_name_for_pid=%p bytes=",entry);
        for(unsigned i=0;i<24;i++)printf("%02x",entry[i]);puts("");
        for(unsigned i=0;i<21;i++)if(entry[i]==0x0f && entry[i+1]==0x05 && entry[i+2]==0xc3) {global=(uint64_t)(uintptr_t)(entry+i+2);break;}
        unsigned char remote[24]={0};
        if(rd((uint64_t)(uintptr_t)entry,remote,sizeof remote) || memcmp(remote,entry,sizeof remote))global=0;
    }
    if(!global)k=KERN_FAILURE;'''
assert old in s;s=s.replace(old,new)
old='printf("WS_CONSTRUCT_RESULT eax=%u r12=%u connection_context=0x%llx\\n",(unsigned)s.__rax,(unsigned)s.__r12,(unsigned long long)s.__rbx);'
new='''uint32_t output=0;uint64_t caller=0;
            kern_return_t output_read=rd(s.__rdx,&output,sizeof output);rd(s.__rsp,&caller,sizeof caller);
            printf("SECURITY_TASKNAME_RESULT kr=%u caller_task_port=%u target_pid=%u output_ptr=0x%llx read_kr=%u output_port=%u caller=0x%llx preferred=0x%llx\\n",(unsigned)s.__rax,(unsigned)s.__rdi,(unsigned)s.__rsi,(unsigned long long)s.__rdx,output_read,output,(unsigned long long)caller,(unsigned long long)(caller-slide));'''
assert old in s;s=s.replace(old,new)
for base in (r,w):(base/'tools/securityd-taskname-watch.c').write_text(s)
print('Created strict syscall-return hardware observer')
