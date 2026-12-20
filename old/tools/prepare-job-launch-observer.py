from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");s=r/"tools/service-stack-probe.c";w=r/"build/service-stack-probe"
for p in (s,w/"service-stack-probe",r/"logs/service-stack-probe-build.json"):
 shutil.copy2(p,w/(p.name+".v8"))
t=s.read_text()
needle='                name,(unsigned long long)words[0],d,label,a,pid118,field11c,b,state164,c,pid3c8);'
assert needle in t
t=t.replace(needle,needle+"""
            uint32_t pending[2]={0},attempts=0,reason=0;uint8_t launch_state=0;uint64_t throttle=0;
            kern_return_t e=read_remote(task,words[0]+0x110,pending,sizeof(pending));
            kern_return_t f=read_remote(task,words[0]+0x1a0,&launch_state,sizeof(launch_state));
            kern_return_t g=read_remote(task,words[0]+0x2d8,&throttle,sizeof(throttle));
            kern_return_t h=read_remote(task,words[0]+0x398,&attempts,sizeof(attempts));
            kern_return_t i=read_remote(task,words[0]+0x3cc,&reason,sizeof(reason));
            printf("STACKPROBE_JOB_LAUNCH service=%s pending_kr=%d field110=%u field114=%u state_kr=%d state1a0=%u throttle_kr=%d throttle2d8=0x%llx attempts_kr=%d attempts398=%u reason_kr=%d reason3cc=%u inferred_layout=launchd21H1320 live_snapshot=1\\n",
                name,e,pending[0],pending[1],f,launch_state,g,(unsigned long long)throttle,h,attempts,i,reason);
""".replace('live_snapshot=1\n"','live_snapshot=1\\n"'))
s.write_text(t)
