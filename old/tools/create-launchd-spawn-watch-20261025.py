from pathlib import Path
import hashlib,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
s=(r/'tools/securityd-pidfortask-watch.c').read_text()
s=s.replace('Observe the native pid_for_task syscall return in genuine securityd.','Observe the native posix_spawn syscall return in genuine PID1; no code patch.')
s=s.replace('SECURITY_WATCH','SPAWN_WATCH').replace('SECURITY_PIDFORTASK_RESULT','SPAWN_RESULT')
s=s.replace('strcmp(path,"/usr/sbin/securityd")','(pid!=1 || strcmp(path,"/sbin/launchd"))')
s=s.replace('kill(pid,SIGCONT);','')
s=s.replace('dlsym(RTLD_DEFAULT,"pid_for_task")','dlsym(RTLD_DEFAULT,"__posix_spawn")')
s=s.replace('pid_for_task=%p','__posix_spawn=%p')
s=s.replace('entry[i+1]==0x05 && entry[i+2]==0xc3','entry[i+1]==0x05')
s=s.replace('int result=1,phase=0;','int result=1,phase=0;unsigned hits=0;')
start=s.index('            uint32_t output=0;uint64_t caller=0;')
end=s.index('            restore_debug();saved_count=0;',start)
replacement='''            ++hits;
            printf("SPAWN_RETURN eax=%u carry=%u adesc=0x%llx pathptr=0x%llx hit=%u\\n",(unsigned)s.__rax,(unsigned)(s.__rflags&1),(unsigned long long)s.__rdx,(unsigned long long)s.__rsi,hits);
            if((unsigned)s.__rax!=22 || !(s.__rflags&1)) {
                s.__rflags|=1ULL<<16;
                thread_set_state(m->thread.name,x86_THREAD_STATE64,(thread_state_t)&s,x86_THREAD_STATE64_COUNT);
                reply_to(m,KERN_SUCCESS);
                if(hits>=96)break;
                continue;
            }
            char image[256]={0};
            if(!rd(s.__rsi,image,sizeof image-1))printf("SPAWN_IMAGE %s\\n",image);
            uint64_t descriptor[14]={0};
            if(!rd(s.__rdx,descriptor,sizeof descriptor)) {
                for(unsigned i=0;i<14;i++)printf("SPAWN_DESC index=%u value=0x%llx\\n",i,(unsigned long long)descriptor[i]);
                if(descriptor[0]>0 && descriptor[0]<=4096) {
                    uint32_t attrs[1024]={0};size_t bytes=(size_t)descriptor[0];
                    if(!rd(descriptor[1],attrs,bytes))for(size_t i=0;i<bytes/4;i++)printf("SPAWN_ATTR offset=0x%zx value=0x%x\\n",i*4,attrs[i]);
                }
                if(descriptor[4]>0 && descriptor[4]<=4096) {
                    uint32_t actions[1024]={0};size_t bytes=(size_t)descriptor[4];
                    if(!rd(descriptor[5],actions,bytes))for(size_t i=0;i<bytes/4;i++)printf("SPAWN_PORT_ACTION offset=0x%zx value=0x%x\\n",i*4,actions[i]);
                }
            }
'''
s=s[:start]+replacement+s[end:]
p=Path('tools/launchd-spawn-watch.c');assert not (r/p).exists();(r/p).write_text(s);shutil.copy2(r/p,w/p)
print(hashlib.sha256(s.encode()).hexdigest())
