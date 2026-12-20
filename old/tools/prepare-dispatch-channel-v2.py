from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/dispatch-channel-probe.c';w=r/'build/dispatch-channel-probe'
for a,b in [(p,w/'source-v1.c'),(w/'dispatch-channel-probe',w/'dispatch-channel-probe-v1'),(r/'logs/dispatch-channel-probe-build.json',w/'build-v1.json')]:shutil.copy2(a,b)
s=p.read_text()
old=' long connected=dispatch_semaphore_wait(c.connected,dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC));\n'
assert old in s;s=s.replace(old,'')
needle=' kr=mach_msg(&m.h,MACH_SEND_MSG|MACH_SEND_TIMEOUT,sizeof(m),0,MACH_PORT_NULL,1000,MACH_PORT_NULL);\n'
assert needle in s;s=s.replace(needle,needle+' /* Connection handler activation may be deferred until channel traffic. */\n'+old)
p.write_text(s)
