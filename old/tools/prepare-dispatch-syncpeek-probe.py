from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/dispatch-mach-probe.c';w=r/'build/dispatch-mach-probe'
for a,b in [(p,w/'source-v1.c'),(w/'dispatch-mach-probe',w/'dispatch-mach-probe-v1'),(r/'logs/dispatch-mach-probe-build.json',w/'build-v1.json')]:shutil.copy2(a,b)
s=p.read_text()
s=s.replace('int pipefd[2],mode,received;','int pipefd[2],mode,received,suspended;\n dispatch_source_t source;')
s=s.replace(' struct context *c=arg;\n if(c->mode==0)', ' struct context *c=arg;\n if(c->mode==3) { dispatch_suspend(c->source);c->suspended=1;c->received=1;dispatch_semaphore_signal(c->done);return; }\n if(c->mode==0)',1)
s=s.replace('if(c->mode==1) mach_port_destroy','if(c->mode==1 || c->mode==3) mach_port_destroy')
s=s.replace('if(mode==1) {','if(mode==1 || mode==3) {')
s=s.replace('mode==1?DISPATCH_SOURCE_TYPE_MACH_RECV:DISPATCH_SOURCE_TYPE_READ,mode==1?c.port:(uintptr_t)c.pipefd[0],0,q','(mode==1||mode==3)?DISPATCH_SOURCE_TYPE_MACH_RECV:DISPATCH_SOURCE_TYPE_READ,(mode==1||mode==3)?c.port:(uintptr_t)c.pipefd[0],mode==3?0x8000:0,q')
s=s.replace(' dispatch_set_context(source,&c);',' c.source=source;\n dispatch_set_context(source,&c);')
key=' long wait=dispatch_semaphore_wait(c.done,dispatch_time(DISPATCH_TIME_NOW,3*NSEC_PER_SEC));\n printf("DISPATCH_EVENT'
new=r''' long wait=dispatch_semaphore_wait(c.done,dispatch_time(DISPATCH_TIME_NOW,3*NSEC_PER_SEC));
 if(mode==3 && wait==0) {
  struct message retained;memset(&retained,0,sizeof(retained));
  c.receive_kr=mach_msg(&retained.h,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof(retained),c.port,0,MACH_PORT_NULL);
  c.marker=retained.marker;
  printf("DISPATCH_PEEK_DRAIN workloop=%d kr=%d marker=0x%llx\n",workloop,c.receive_kr,(unsigned long long)c.marker);
  c.received=c.receive_kr==KERN_SUCCESS;
 }
 printf("DISPATCH_EVENT'''
assert key in s;s=s.replace(key,new,1)
s=s.replace('mode==1?"mach":"pipe"','mode==3?"mach_peek":mode==1?"mach":"pipe"')
s=s.replace(' dispatch_source_cancel(source);',' if(c.suspended) dispatch_resume(source);\n dispatch_source_cancel(source);')
s=s.replace('for(int mode=0;mode<3;mode++)','for(int mode=0;mode<4;mode++)')
p.write_text(s)
p=r/'tools/build-dispatch-mach-probe.py';s=p.read_text().replace('Six bounded real async/Mach-receive/pipe-source payload delivery cases across serial/workloop queues. Native runtime required.','Eight bounded async/Mach-receive/pipe-source/launchd-style SYNC_PEEK cases across serial/workloop queues. Peek must leave payload queued for later receive; native runtime required.')
p.write_text(s);compile(s,str(p),'exec')
