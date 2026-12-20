from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/service-stack-probe.c';w=r/'build/service-stack-probe'
for a,b in [(p,w/'service-stack-probe-v7.c'),(w/'service-stack-probe',w/'service-stack-probe-v7'),(r/'logs/service-stack-probe-build.json',w/'service-stack-probe-v7-build.json')]:shutil.copy2(a,b)
s=p.read_text()
old='''        ++matched;
    }
    printf("STACKPROBE_ENDPOINT_SUMMARY'''
new=r'''        if(kr==KERN_SUCCESS && user_address(words[0])) {
            uint8_t state_bytes[16]={0};uint32_t state164=0;int32_t pid3c8=0;
            char label[128]={0};
            kern_return_t a=read_remote(task,words[0]+0x118,state_bytes,sizeof(state_bytes));
            kern_return_t b=read_remote(task,words[0]+0x164,&state164,sizeof(state164));
            kern_return_t c=read_remote(task,words[0]+0x3c8,&pid3c8,sizeof(pid3c8));
            kern_return_t d=read_remote(task,words[0]+0x518,label,sizeof(label)-1);
            int32_t pid118=0;int16_t field11c=0;memcpy(&pid118,state_bytes,4);memcpy(&field11c,state_bytes+4,2);
            printf("STACKPROBE_ENDPOINT_OWNER service=%s owner=0x%llx label_kr=%d label=%s state118_kr=%d field118=%d field11c=%d state164_kr=%d state164=0x%x state3c8_kr=%d field3c8=%d inferred_layout=launchd21H1320 live_snapshot=1\n",
                name,(unsigned long long)words[0],d,label,a,pid118,field11c,b,state164,c,pid3c8);
        }
        ++matched;
    }
    printf("STACKPROBE_ENDPOINT_SUMMARY'''
assert old in s;s=s.replace(old,new)
p.write_text(s)
