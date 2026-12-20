/*
 * Direct ARM64 guest test of Big Sur dyld notification MIG 3456/3459 and
 * Mach trap -13. Uses real kernel IPC; no userspace compatibility library.
 * Build scalar-only to keep the independent raw-fork SIMD question isolated.
 */
typedef unsigned int u32;
typedef unsigned long u64;
typedef unsigned char u8;
struct result { long value, second, error; };
static struct result sc8(long n, long a0, long a1, long a2, long a3,
                         long a4, long a5, long a6, long a7) {
    register long x0 __asm__("x0")=a0, x1 __asm__("x1")=a1;
    register long x2 __asm__("x2")=a2, x3 __asm__("x3")=a3;
    register long x4 __asm__("x4")=a4, x5 __asm__("x5")=a5;
    register long x6 __asm__("x6")=a6, x7 __asm__("x7")=a7;
    register long x16 __asm__("x16")=n;
    long carry;
    __asm__ volatile("svc #0x80\n\tcset %w2, cs"
        : "+r"(x0), "+r"(x1), "=r"(carry)
        : "r"(x2), "r"(x3), "r"(x4), "r"(x5), "r"(x6), "r"(x7), "r"(x16)
        : "cc", "memory");
    return (struct result){x0,x1,carry};
}
static struct result sc(long n,long a0,long a1,long a2,long a3,long a4,long a5) {
    return sc8(n,a0,a1,a2,a3,a4,a5,0,0);
}
static void print(const char *s) {
    long n=0; while(s[n]) n++; (void)sc(4,1,(long)s,n,0,0,0);
}
static void number(long n) {
    char b[32]; long i=31; b[i--]='\n';
    if(n<0) { print("-"); n=-n; }
    do { b[i--]=(char)('0'+n%10); n/=10; } while(n);
    (void)sc(4,1,(long)(b+i+1),31-i,0,0,0);
}
static void finish(long n) {
    (void)sc(1,n,0,0,0,0,0); for(;;) {}
}
static long checks, failures;
static void check(const char *name, int yes) {
    checks++; if(!yes) failures++;
    print(yes?"RAVYN-DYLD-CHECK PASS ":"RAVYN-DYLD-CHECK FAIL ");
    print(name); print("\n");
}
static void checkkr(const char *name,long got,long expected) {
    check(name,got==expected);
    if(got!=expected) { print("RAVYN-DYLD-GOT="); number(got);
                       print("RAVYN-DYLD-EXPECTED="); number(expected); }
}
enum { K_SUCCESS=0, K_NO_SPACE=3, K_INVALID_ARGUMENT=4, K_FAILURE=5,
       K_MEMORY_FAILURE=9, K_MEMORY_ERROR=10, K_INVALID_NAME=15,
       K_INVALID_TASK=16, K_INVALID_RIGHT=17, K_RIGHT_EXISTS=21 };
static u32 self, reply;
static union { u64 align; u8 b[512]; } msg;
static void zero(void *p,u64 n) { u8 *b=p; for(u64 i=0;i<n;i++) b[i]=0; }
static void put32(u32 at,u32 x) { *(u32 *)(msg.b+at)=x; }
static u32 get32(u32 at) { return *(u32 *)(msg.b+at); }
static void put64(u32 at,u64 x) { put32(at,(u32)x); put32(at+4,(u32)(x>>32)); }
static u64 get64(u32 at) { return (u64)get32(at)|((u64)get32(at+4)<<32); }
static void header(u32 target,u32 id,u32 size,int complex) {
    zero(msg.b,sizeof(msg.b));
    put32(0,19U|(21U<<8)|(complex?0x80000000U:0));
    put32(4,size); put32(8,target); put32(12,reply); put32(20,id);
}
/* NDR 2.0, little-endian integer representation, ASCII, IEEE. */
static void ndr(u32 at) { put32(at,0); put32(at+4,1); }
static long rpc(u32 id,u32 size) {
    struct result r=sc8(-31,(long)msg.b,0x113,size,sizeof(msg.b),reply,2000,0,0);
    if(r.value) return r.value;
    if(get32(20)!=id+100 || get32(4)<36 || (get32(0)&0x80000000U))
        return -10001;
    return (long)(int)get32(32);
}
static long regport(u32 task,u32 port) {
    header(task,3456,40,1); put32(24,1); put32(28,port);
    put32(36,20U<<16); /* MACH_MSG_TYPE_MAKE_SEND, MACH_MSG_PORT_DESCRIPTOR */
    return rpc(3456,40);
}
static long unregport(u32 task,u32 port) {
    header(task,3459,36,0); ndr(24); put32(32,port);
    return rpc(3459,36);
}
static long getrefs(u32 port,u32 right,u32 *refs) {
    header(self,3207,40,0); ndr(24); put32(32,port); put32(36,right);
    long kr=rpc(3207,40); if(!kr && get32(4)>=40) *refs=get32(36);
    return kr;
}
static int refs_equal(u32 port,u32 refs) {
    u32 actual=~0U; return getrefs(port,0,&actual)==0 && actual==refs;
}
static long allocport(u32 *port) { return sc(-16,self,1,(long)port,0,0,0).value; }
static long destroy(u32 port) { return sc(-17,self,port,0,0,0,0).value; }
static long dealloc(u32 port) { return sc(-18,self,port,0,0,0,0).value; }
static long notify_get(u32 *names,u32 *count) {
    return sc(-13,(long)names,(long)count,0,0,0,0).value;
}
static int no_senders(u32 port) {
    u32 status[10], count=10; zero(status,sizeof(status));
    return sc(-40,self,port,2,(long)status,(long)&count,0).value==0
           && count==10 && status[6]==0;
}
static int have_senders(u32 port) {
    u32 status[10], count=10; zero(status,sizeof(status));
    return sc(-40,self,port,2,(long)status,(long)&count,0).value==0
           && count==10 && status[6]!=0;
}
static int list_is(u32 *want,u32 want_count,int release) {
    u32 names[8], count=8; zero(names,sizeof(names));
    long kr=notify_get(names,&count); int yes=kr==0 && count==want_count;
    if(kr==0) {
        for(u32 i=0;i<count;i++) {
            int seen=0;
            for(u32 j=0;j<want_count;j++) if(names[i]==want[j]) seen++;
            if(seen!=1) yes=0;
            for(u32 j=0;j<i;j++) if(names[i]==names[j]) yes=0;
            if(release && dealloc(names[i])!=0) yes=0;
        }
    }
    return yes;
}
static int all_refs(u32 *ports,u32 n,u32 refs) {
    int yes=1; for(u32 i=0;i<n;i++) if(!refs_equal(ports[i],refs)) yes=0;
    return yes;
}
static void wait_short(void) {
    struct { long sec, usec; } tv={0,20000};
    (void)sc(93,0,0,0,0,(long)&tv,0);
}
static int wait_child(long pid,int expected) {
    int status=0; struct result r;
    do { r=sc(7,pid,(long)&status,0,0,0,0); } while(r.error && r.value==4);
    return !r.error && status==expected;
}
static long dyld_info(u32 task,u64 *address) {
    header(task,3405,40,0); ndr(24); put32(32,17); put32(36,5);
    long kr=rpc(3405,40);
    if(!kr) {
        if(get32(4)<60 || get32(36)!=5 || get32(56)!=1) return -10002;
        *address=get64(40);
    }
    return kr;
}
static long read32(u32 task,u64 address,u32 *value) {
    header(task,4808,56,0); ndr(24); put64(32,address);
    put64(40,4); put64(48,(u64)value);
    long kr=rpc(4808,56);
    if(!kr && (get32(4)<44 || get64(36)!=4)) return -10003;
    return kr;
}
static void remote_lifetime(void) {
    u32 receive=0, task=0, name_task=0; u64 info=0; u32 magic=0;
    long kr=allocport(&receive); checkkr("remote receive allocation",kr,0);
    if(kr) return;
    struct result f=sc(2,0,0,0,0,0,0);
    if(f.error) { check("remote fork",0); (void)destroy(receive); return; }
    if(f.second) {
        const char *argv[]={"/bin/sleep","30",0};
        const char *env[]={"PATH=/bin:/usr/bin:/sbin:/usr/sbin",0};
        (void)sc(59,(long)argv[0],(long)argv,(long)env,0,0,0); finish(71);
    }
    long child=f.value;
    for(int i=0;i<150;i++) {
        struct result r=sc(539,self,child,(long)&task,0,0,0);
        if(!r.error && !r.value && task) {
            if(dyld_info(task,&info)==0 && info) break;
            (void)dealloc(task); task=0;
        }
        wait_short();
    }
    check("remote READ port and real Apple dyld info",task!=0 && info!=0);
    if(task && info) {
        kr=sc(-44,self,child,(long)&name_task,0,0,0).value;
        checkkr("remote NAME port",kr,0);
        if(!kr) {
            checkkr("NAME capability cannot register",regport(name_task,receive),K_INVALID_TASK);
            check("rejected NAME registration releases send right",no_senders(receive));
            (void)dealloc(name_task);
        }
        checkkr("READ capability registration",regport(task,receive),0);
        check("target holds notifier send right",have_senders(receive));
        kr=read32(task,info+200,&magic);
        check("remote dyld magic published atomically",kr==0 && magic==0x49414e46U);
        checkkr("READ capability deregistration",unregport(task,receive),0);
        magic=~0U; kr=read32(task,info+200,&magic);
        check("last deregistration clears remote dyld magic",kr==0 && magic==0);
        check("last deregistration releases final send right",no_senders(receive));
        checkkr("registration before target exit",regport(task,receive),0);
    }
    struct result k=sc(37,child,15,0,0,0,0);
    check("terminate only probe child",!k.error && k.value==0);
    check("probe child reaped after SIGTERM",wait_child(child,15));
    if(task && info) check("target exit releases retained notifier",no_senders(receive));
    if(task) (void)dealloc(task);
    checkkr("remote receive destruction",destroy(receive),0);
}
long probe_main(void) {
    self=(u32)sc(-28,0,0,0,0,0,0).value;
    reply=(u32)sc(-26,0,0,0,0,0,0).value;
    check("task self and bounded RPC reply ports",self!=0 && reply!=0);
    if(!self || !reply) return 1;
    u32 ports[9], names[8], count; zero(ports,sizeof(ports));
    long kr; int yes=1;
    for(int i=0;i<9;i++) if(allocport(&ports[i])!=0) yes=0;
    check("allocate nine distinct receive rights",yes);
    if(!yes) return 1;
    checkkr("null receive name rejected",unregport(self,0),K_INVALID_NAME);
    checkkr("send-only name cannot deregister",unregport(self,self),K_INVALID_RIGHT);
    checkkr("null notifier rejected",regport(self,0),K_INVALID_RIGHT);
    count=0; checkkr("zero capacity rejected",notify_get(names,&count),K_NO_SPACE);
    count=8; checkkr("null names pointer rejected",notify_get((u32 *)0,&count),K_INVALID_ARGUMENT);
    checkkr("unmapped count pointer rejected",notify_get(names,(u32 *)0x20000),K_MEMORY_FAILURE);
    check("empty notifier list",list_is(ports,0,1));
    yes=1; for(int i=0;i<8;i++) if(regport(self,ports[i])!=0) yes=0;
    check("register all eight notifier slots",yes);
    check("MAKE_SEND preserves caller receive-only ownership",all_refs(ports,8,0));
    checkkr("duplicate registration rejected",regport(self,ports[0]),K_RIGHT_EXISTS);
    checkkr("ninth registration rejected at capacity",regport(self,ports[8]),K_NO_SPACE);
    check("capacity rejection releases offered send right",no_senders(ports[8]));
    count=4; checkkr("undersized copyout rejected",notify_get(names,&count),K_NO_SPACE);
    check("undersized copyout rolls back all user send references",all_refs(ports,8,0));
    count=8; checkkr("unmapped names copyout rejected",notify_get((u32 *)0x20000,&count),K_MEMORY_ERROR);
    check("copyout fault rolls back all user send references",all_refs(ports,8,0));
    check("all active ports copied out once",list_is(ports,8,0));
    check("get trap creates one user send reference per notifier",all_refs(ports,8,1));
    check("second get returns same active ports",list_is(ports,8,0));
    check("second get increments user references",all_refs(ports,8,2));
    yes=1;
    for(int i=0;i<8;i++) {
        if(dealloc(ports[i]) || dealloc(ports[i])) yes=0;
    }
    check("copied send references released",yes && all_refs(ports,8,0));
    checkkr("destroy one registered receiver",destroy(ports[0]),0);
    ports[0]=ports[8];
    check("dead notification right pruned",list_is(ports+1,7,1));
    checkkr("dead notifier slot reused",regport(self,ports[0]),0);
    check("live notifier set after slot reuse",list_is(ports,8,1));
    yes=1; for(int i=0;i<8;i++) if(unregport(self,ports[i])!=0) yes=0;
    check("deregister eight receive-owned notifications",yes);
    yes=1; for(int i=0;i<8;i++) if(!no_senders(ports[i])) yes=0;
    check("deregistration and duplicate-error cleanup release all sends",yes);
    checkkr("unregistered receive right returns failure",unregport(self,ports[0]),K_FAILURE);
    check("empty list after last deregistration",list_is(ports,0,1));

    checkkr("registration before fork",regport(self,ports[0]),0);
    struct result f=sc(2,0,0,0,0,0,0);
    if(f.error) check("fork inheritance",0);
    else if(f.second) {
        count=8; kr=notify_get(names,&count);
        finish(kr==0 && count==0?0:72);
    } else {
        check("fork child inherits no notifier rights",wait_child(f.value,0));
        check("parent notification survives fork",list_is(ports,1,1));
    }
    checkkr("parent deregistration after fork",unregport(self,ports[0]),0);
    yes=1; for(int i=0;i<8;i++) if(destroy(ports[i])!=0) yes=0;
    check("all self-test receive rights destroyed",yes);
    remote_lifetime();
    print("RAVYN-DYLD-CHECKS="); number(checks);
    print("RAVYN-DYLD-FAILURES="); number(failures);
    return failures?1:0;
}
__asm__(".text\n.globl _start\n.p2align 2\n_start:\nmov x29, sp\nbl _probe_main\nmov x16, #1\nsvc #0x80\nb .\n");
