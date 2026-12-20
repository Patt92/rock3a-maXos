/* Static ARM64 guest probe for the opt-in selector-2 compatibility API. */
typedef unsigned long u64;
struct result { long value; long second; long error; };
static struct result sc(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
    register long x0 __asm__("x0")=a0, x1 __asm__("x1")=a1, x2 __asm__("x2")=a2;
    register long x3 __asm__("x3")=a3, x4 __asm__("x4")=a4, x5 __asm__("x5")=a5;
    register long x16 __asm__("x16")=n;
    long carry;
    __asm__ volatile("svc #0x80\n\tcset %w2, cs" : "+r"(x0), "+r"(x1), "=r"(carry) : "r"(x2), "r"(x3), "r"(x4), "r"(x5), "r"(x16) : "cc", "memory");
    return (struct result){x0,x1,carry};
}
static void print(const char *s) { long n=0; while(s[n]) n++; sc(4,1,(long)s,n,0,0,0); }
static void number(long v) { char b[32]; long i=31; b[i--]='\n'; do { b[i--]='0'+(v%10); v/=10; } while(v); sc(4,1,(long)(b+i+1),31-i,0,0,0); }
static void finish(long status) { sc(1,status,0,0,0,0,0); for(;;){} }
static const char operation[]="process-info-pidinfo";
static u64 answer;
struct query { u64 result,pid,operation,filter,argument,flags,reserved[7]; };
static struct query q;
static unsigned char ident[64];
static int identify(long pid) {
    struct result r=sc(336,2,pid,17,0,(long)ident,64);
    if(r.error || r.value!=56) return 0;
    q.pid=pid; q.reserved[0]=*(unsigned int*)(ident+32); return 1;
}
static void init(void) { for(int i=0;i<13;i++) ((u64*)&q)[i]=0; q.result=(u64)&answer; q.operation=(u64)operation; q.flags=0x40000000; answer=99; }
static struct result query(void) { return sc(381,(long)"Sandbox",2,(long)&q,0,0,0); }
static long checks,failures;
static void check(const char *name,int okay) { checks++; if(!okay) failures++; print(okay?"RAVYN-PERMISSIONS-CHECK PASS ":"RAVYN-PERMISSIONS-CHECK FAIL "); print(name); print("\n"); }
static void nonroot(void) {
    struct result r=sc(23,501,0,0,0,0,0);
    if(r.error) finish(61);
    init(); if(!identify(sc(20,0,0,0,0,0,0).value)) finish(62);
    r=query(); print("RAVYN-PERMISSIONS-NONROOT-ERRNO="); number(r.error?r.value:0); print("RAVYN-PERMISSIONS-NONROOT-PID="); number(q.pid); print("RAVYN-PERMISSIONS-NONROOT-GENERATION="); number(q.reserved[0]); print("RAVYN-PERMISSIONS-NONROOT-UID="); number(sc(24,0,0,0,0,0,0).value); print("RAVYN-PERMISSIONS-NONROOT-DENIED="); number(answer);
    if(r.error || answer!=1) finish(63);
    const char *argv[]={"/bin/launchctl","print","system/org.ravyn.arm64-probe",0};
    const char *envp[]={0};
    sc(59,(long)argv[0],(long)argv,(long)envp,0,0,0); finish(64);
}
long probe_main(void) {
    struct result r; long self=sc(20,0,0,0,0,0,0).value;
    init(); check("identity",identify(self));
    r=query(); check("root self allowed",!r.error && answer==0);
    q.reserved[0]++; r=query(); check("stale exec generation ESRCH",r.error && r.value==3);
    q.reserved[0]--; q.operation=(u64)"ravyn-unsupported"; r=query(); check("unknown operation ENOPOLICY",r.error && r.value==103);
    q.operation=(u64)operation; q.flags=0x80000000; r=query(); check("unknown flags ENOPOLICY",r.error && r.value==103);
    q.flags=0x40000000; q.result=0x20000; r=query(); check("unmapped result EFAULT",r.error && r.value==14);
    q.result=(u64)&answer; q.filter=6; r=query(); check("wrong filter ENOPOLICY",r.error && r.value==103);
    init(); check("PID1 identity",identify(1)); r=query(); check("foreign broker EPERM",r.error && r.value==1);
    r=sc(2,0,0,0,0,0,0); if(r.error) { check("fork nonroot",0); } else if(r.second) { nonroot(); } else {
        long child=r.value; int status=0; do { r=sc(7,child,(long)&status,0,0,0,0); } while(r.error && r.value==4);
        check("nonroot query denied and launchctl EPERM",!r.error && status==256);
    }
    print("RAVYN-PERMISSIONS-CHECKS="); number(checks); print("RAVYN-PERMISSIONS-FAILURES="); number(failures);
    return failures?1:0;
}
__asm__(".text\n.globl _start\n.p2align 2\n_start:\nmov x29, sp\nbl _probe_main\nmov x16, #1\nsvc #0x80\nb .\n");
