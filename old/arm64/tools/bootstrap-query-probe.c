/* Scalar ARM64 guest probe for root-only job creation and genuine launchctl denial. */
typedef unsigned long u64;
struct result { long value, second, error; };
static struct result sc(long n,long a0,long a1,long a2,long a3,long a4,long a5) {
    register long x0 __asm__("x0")=a0,x1 __asm__("x1")=a1,x2 __asm__("x2")=a2;
    register long x3 __asm__("x3")=a3,x4 __asm__("x4")=a4,x5 __asm__("x5")=a5;
    register long x16 __asm__("x16")=n; long carry;
    __asm__ volatile("svc #0x80\n\tcset %w2, cs" : "+r"(x0),"+r"(x1),"=r"(carry) : "r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x16) : "cc","memory");
    return (struct result){x0,x1,carry};
}
static void print(const char *s) { long n=0;while(s[n])n++;sc(4,1,(long)s,n,0,0,0); }
static void number(long v) { char b[32];long i=31;b[i--]='\n';do{b[i--]='0'+v%10;v/=10;}while(v);sc(4,1,(long)(b+i+1),31-i,0,0,0); }
static void finish(long status) { sc(1,status,0,0,0,0,0);for(;;){} }
struct query { u64 result,pid,operation,filter,argument,flags,reserved[7]; };
static struct query q;static u64 answer;static unsigned char ident[64];
static int init(void) {
    struct result r;for(int i=0;i<13;i++)((u64*)&q)[i]=0;
    q.result=(u64)&answer;q.pid=sc(20,0,0,0,0,0,0).value;
    q.operation=(u64)"job-creation";q.flags=0x40000000;answer=99;
    r=sc(336,2,q.pid,17,0,(long)ident,64);
    if(r.error||r.value!=56)return 0;q.reserved[0]=*(unsigned int*)(ident+32);return 1;
}
static struct result query(void) { return sc(381,(long)"Sandbox",2,(long)&q,0,0,0); }
static long checks,failures;
static void check(const char *name,int okay) {checks++;if(!okay)failures++;print(okay?"RAVYN-BOOTSTRAP-CHECK PASS ":"RAVYN-BOOTSTRAP-CHECK FAIL ");print(name);print("\n");}
static void nonroot(void) {
    struct result r=sc(23,501,0,0,0,0,0);if(r.error)finish(61);
    if(sc(24,0,0,0,0,0,0).value!=501||!init())finish(62);
    r=query();print("RAVYN-BOOTSTRAP-NONROOT-QUERY-ERRNO=");number(r.error?r.value:0);
    print("RAVYN-BOOTSTRAP-NONROOT-DENIED=");number(answer);
    print("RAVYN-BOOTSTRAP-NONROOT-UID=");number(sc(24,0,0,0,0,0,0).value);
    if(r.error||answer!=1)finish(63);
    const char *argv[]={"/bin/launchctl","bootstrap","system","/private/tmp/org.ravyn.arm64-bootstrap-denied.plist",0};
    const char *envp[]={0};sc(59,(long)argv[0],(long)argv,(long)envp,0,0,0);finish(64);
}
long probe_main(void) {
    struct result r;check("root identity",sc(24,0,0,0,0,0,0).value==0&&init());
    r=query();check("root self job-creation allowed",!r.error&&answer==0);
    r=sc(2,0,0,0,0,0,0);
    if(r.error)check("nonroot bootstrap child",0);
    else if(r.second)nonroot();
    else {
        long child=r.value;int status=0;
        do{r=sc(7,child,(long)&status,0,0,0,0);}while(r.error&&r.value==4);
        print("RAVYN-BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS=");number(status>>8);
        check("nonroot direct denial and launchctl bootstrap refusal",!r.error&&(status==256||status==1280));
    }
    print("RAVYN-BOOTSTRAP-CHECKS=");number(checks);print("RAVYN-BOOTSTRAP-FAILURES=");number(failures);
    return failures?1:0;
}
__asm__(".text\n.globl _start\n.p2align 2\n_start:\nmov x29, sp\nbl _probe_main\nmov x16, #1\nsvc #0x80\nb .\n");
