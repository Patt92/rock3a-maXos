/*
 * Raw Darwin ARM64 syscall probe for the opt-in restricted-file experiment.
 * Constants/layouts are from this tree's bsd/sys/{attr,mman,stat,fcntl}.h and
 * bsd/kern/syscalls.master. No Apple library or entitlement is replaced.
 * Run only in a disposable root prepared by build-sandbox-mutation-root-01.py.
 */
typedef unsigned int u32;
typedef unsigned long u64;
struct result { long value, second, error; };
struct attrlist { unsigned short count, reserved; u32 common, vol, dir, file, fork; };
static long checks, failures;
static const char restricted[]="/private/tmp/ravyn-sandbox-fixtures/restricted-file";
static const char ordinary[]="/private/tmp/ravyn-sandbox-fixtures/ordinary-file";
static const char replacement[]="/private/tmp/ravyn-sandbox-fixtures/replacement-file";
#define BASE "/private/tmp/ravyn-sandbox-fixtures"
#define RESTRICTED 0x00080000U
#define FLAGS_ATTR 0x00040000U
#define ACCESSMASK_ATTR 0x00020000U
#define PAGE 16384

static struct result sc(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
    register long x0 __asm__("x0")=a0, x1 __asm__("x1")=a1, x2 __asm__("x2")=a2;
    register long x3 __asm__("x3")=a3, x4 __asm__("x4")=a4, x5 __asm__("x5")=a5;
    register long x16 __asm__("x16")=n;
    long carry;
    __asm__ volatile("svc #0x80\n\tcset %w2, cs" : "+r"(x0), "+r"(x1), "=r"(carry)
        : "r"(x2), "r"(x3), "r"(x4), "r"(x5), "r"(x16) : "cc", "memory");
    return (struct result){x0,x1,carry};
}
static void print(const char *s) { long n=0; while(s[n]) n++; sc(4,1,(long)s,n,0,0,0); }
static void number(long v) { char b[32]; long i=31; b[i--]='\n'; do { b[i--]='0'+v%10; v/=10; } while(v); sc(4,1,(long)(b+i+1),31-i,0,0,0); }
static void check(const char *name, int okay) {
    checks++; if(!okay) failures++;
    print(okay?"RAVYN-MUTATION PASS ":"RAVYN-MUTATION FAIL "); print(name); print("\n");
}
static void expect(const char *name, struct result r, long error) {
    check(name,error ? r.error && r.value==error : !r.error);
    if((error && (!r.error || r.value!=error)) || (!error && r.error)) {
        print("RAVYN-MUTATION-ACTUAL-ERRNO="); number(r.error?r.value:0);
    }
}
static long open_rw(const char *path) { struct result r=sc(5,(long)path,2,0,0,0,0); return r.error?-1:r.value; }
static void close_fd(long fd) { if(fd>=0) sc(6,fd,0,0,0,0,0); }
static long flags(const char *path) {
    struct attrlist al={5,0,FLAGS_ATTR,0,0,0,0};
    u32 value[2]={0,0}; struct result r=sc(220,(long)path,(long)&al,(long)value,sizeof(value),0,0);
    return r.error || value[0]!=8 ? -1 : value[1];
}
static struct result set_attr(const char *path,u32 attr,u32 value) {
    struct attrlist al={5,0,attr,0,0,0,0};
    return sc(221,(long)path,(long)&al,(long)&value,sizeof(value),0,0);
}
static int original_intact(void) {
    static char data[512];
    struct result r=sc(5,(long)restricted,0,0,0,0,0);
    long fd=r.value,total=0; int okay=!r.error;
    if(!okay) return 0;
    do {
        r=sc(3,fd,(long)data,sizeof(data),0,0,0);
        if(r.error) { okay=0; break; }
        for(long i=0;i<r.value;i++) if(data[i]!='R') okay=0;
        total+=r.value;
    } while(r.value>0 && total<=PAGE);
    close_fd(fd); return okay && total==PAGE;
}
static int first_byte(const char *path,char expected) {
    char value=0; struct result r=sc(5,(long)path,0,0,0,0,0);
    if(r.error) return 0;
    long fd=r.value; r=sc(3,fd,(long)&value,1,0,0,0); close_fd(fd);
    return !r.error && r.value==1 && value==expected;
}
static void mapping_checks(long rfd,long ofd) {
    struct result r;
    r=sc(197,0,PAGE,3,1,rfd,0);
    expect("restricted MAP_SHARED write denied",r,1);
    if(!r.error) sc(73,r.value,PAGE,0,0,0,0);
    r=sc(197,0,PAGE,1,1,rfd,0);
    expect("restricted MAP_SHARED read allowed",r,0);
    if(!r.error) {
        long ptr=r.value;
        expect("restricted shared mprotect write denied",sc(74,ptr,PAGE,3,0,0,0),13);
        expect("restricted shared munmap",sc(73,ptr,PAGE,0,0,0,0),0);
    }
    r=sc(197,0,PAGE,3,2,rfd,0);
    expect("restricted MAP_PRIVATE write allowed",r,0);
    if(!r.error) {
        volatile char *ptr=(volatile char *)r.value; ptr[0]='P';
        check("private mapping accepts private change",ptr[0]=='P');
        expect("restricted private munmap",sc(73,r.value,PAGE,0,0,0,0),0);
        check("private change does not alter restricted file",original_intact());
    }
    r=sc(197,0,PAGE,3,1,ofd,0);
    expect("ordinary MAP_SHARED write allowed",r,0);
    if(!r.error) {
        volatile char *ptr=(volatile char *)r.value; ptr[0]='M';
        expect("ordinary shared msync",sc(65,r.value,PAGE,0x10,0,0,0),0);
        expect("ordinary shared munmap",sc(73,r.value,PAGE,0,0,0,0),0);
        check("ordinary shared change persisted",first_byte(ordinary,'M'));
    }
    r=sc(197,0,PAGE,1,1,ofd,0);
    expect("ordinary MAP_SHARED read allowed",r,0);
    if(!r.error) {
        long ptr=r.value;
        expect("ordinary shared mprotect write allowed",sc(74,ptr,PAGE,3,0,0,0),0);
        expect("ordinary shared read munmap",sc(73,ptr,PAGE,0,0,0,0),0);
    }
}
static void namespace_checks(void) {
    struct result r;
    expect("restricted unlink denied",sc(10,(long)restricted,0,0,0,0,0),1);
    expect("restricted source rename denied",sc(128,(long)restricted,(long)(BASE "/renamed-restricted"),0,0,0,0),1);
    expect("restricted target replace denied",sc(128,(long)replacement,(long)restricted,0,0,0,0),1);
    expect("restricted hardlink denied",sc(9,(long)restricted,(long)(BASE "/restricted-link"),0,0,0,0),1);
    expect("restricted directory rmdir denied",sc(137,(long)(BASE "/restricted-empty-dir"),0,0,0,0,0),1);
    r=sc(5,(long)(BASE "/restricted-dir/new"),0x602,0644,0,0,0);
    expect("restricted parent create denied",r,1); if(!r.error) close_fd(r.value);
    expect("restricted parent mkdir denied",sc(136,(long)(BASE "/restricted-dir/new-dir"),0755,0,0,0,0),1);
    expect("restricted parent symlink denied",sc(57,(long)"inside",(long)(BASE "/restricted-dir/new-link"),0,0,0,0),1);
    expect("restricted parent unlink ordinary child denied",sc(10,(long)(BASE "/restricted-dir/preexisting-unflagged"),0,0,0,0,0),1);
    expect("restricted source parent rename denied",sc(128,(long)(BASE "/restricted-dir/preexisting-unflagged"),(long)(BASE "/moved-out"),0,0,0,0),1);
    expect("restricted target parent rename denied",sc(128,(long)replacement,(long)(BASE "/restricted-dir/moved-in"),0,0,0,0),1);
    expect("restricted parent hardlink denied",sc(9,(long)ordinary,(long)(BASE "/restricted-dir/new-hardlink"),0,0,0,0),1);
    expect("restricted data exchange denied",sc(223,(long)restricted,(long)replacement,0,0,0,0),1);
    r=sc(5,(long)(BASE "/ordinary-dir/new"),0x602,0644,0,0,0);
    expect("ordinary parent create allowed",r,0); if(!r.error) close_fd(r.value);
    expect("ordinary rename allowed",sc(128,(long)(BASE "/ordinary-dir/new"),(long)(BASE "/ordinary-dir/renamed"),0,0,0,0),0);
    expect("ordinary hardlink allowed",sc(9,(long)ordinary,(long)(BASE "/ordinary-dir/new-hardlink"),0,0,0,0),0);
    expect("ordinary hardlink unlink allowed",sc(10,(long)(BASE "/ordinary-dir/new-hardlink"),0,0,0,0,0),0);
    expect("ordinary unlink allowed",sc(10,(long)(BASE "/ordinary-dir/renamed"),0,0,0,0,0),0);
    expect("ordinary mkdir allowed",sc(136,(long)(BASE "/ordinary-dir/new-dir"),0755,0,0,0,0),0);
    expect("ordinary rmdir allowed",sc(137,(long)(BASE "/ordinary-dir/new-dir"),0,0,0,0,0),0);
}
long probe_main(void) {
    struct result r; long rfd,ofd;
    check("root caller",sc(24,0,0,0,0,0,0).value==0);
    check("restricted fixture flag",flags(restricted)==RESTRICTED);
    check("ordinary fixture flag",flags(ordinary)==0);
    check("restricted parent fixture flag",flags(BASE "/restricted-dir")==RESTRICTED);
    check("restricted child fixture reflects inherited bit",flags(BASE "/restricted-dir/inside")==RESTRICTED);
    check("pre-existing offline child intentionally unflagged",flags(BASE "/restricted-dir/preexisting-unflagged")==0);
    check("initial restricted data intact",original_intact());
    rfd=open_rw(restricted); ofd=open_rw(ordinary);
    check("restricted open without mutation allowed",rfd>=0);
    check("ordinary writable open allowed",ofd>=0);
    expect("restricted write denied",sc(4,rfd,(long)"W",1,0,0,0),1);
    expect("ordinary write allowed",sc(4,ofd,(long)"W",1,0,0,0),0);
    expect("restricted truncate denied",sc(200,(long)restricted,0,0,0,0,0),1);
    expect("restricted ftruncate denied",sc(201,rfd,0,0,0,0,0),1);
    r=sc(5,(long)restricted,0x402,0,0,0,0);
    expect("restricted O_TRUNC denied",r,1); if(!r.error) close_fd(r.value);
    expect("ordinary ftruncate allowed",sc(201,ofd,PAGE/2,0,0,0,0),0);
    expect("ordinary truncate allowed",sc(200,(long)ordinary,PAGE,0,0,0,0),0);
    expect("restricted chflags clear denied",sc(34,(long)restricted,0,0,0,0,0),1);
    expect("restricted fchflags clear denied",sc(35,rfd,0,0,0,0,0),1);
    expect("ordinary chflags cannot forge restricted",sc(34,(long)ordinary,RESTRICTED,0,0,0,0),1);
    expect("ordinary fchflags cannot forge restricted",sc(35,ofd,RESTRICTED,0,0,0,0),1);
    expect("restricted setattrlist flags denied",set_attr(restricted,FLAGS_ATTR,0),1);
    expect("ordinary setattrlist cannot forge restricted",set_attr(ordinary,FLAGS_ATTR,RESTRICTED),1);
    expect("restricted setattrlist access mask denied",set_attr(restricted,ACCESSMASK_ATTR,0600),1);
    expect("ordinary setattrlist access mask allowed",set_attr(ordinary,ACCESSMASK_ATTR,0600),0);
    expect("ordinary chflags other flag allowed",sc(34,(long)ordinary,0x8000,0,0,0,0),0);
    check("ordinary user flag stored",flags(ordinary)==0x8000);
    expect("ordinary setattrlist flags allowed",set_attr(ordinary,FLAGS_ATTR,0),0);
    check("restricted bit retained and ordinary bit absent",flags(restricted)==RESTRICTED && flags(ordinary)==0);
    {
        struct attrlist al={5,0,0,0,0,0x200,0}; u64 length=0;
        expect("setattrlist data length invalid on both classes",sc(221,(long)restricted,(long)&al,(long)&length,sizeof(length),0,0),22);
        expect("ordinary setattrlist data length also invalid",sc(221,(long)ordinary,(long)&al,(long)&length,sizeof(length),0,0),22);
    }
    if(original_intact()) mapping_checks(rfd,ofd);
    else check("restricted fixture remains safe for mapping tests",0);
    expect("restricted chmod denied",sc(15,(long)restricted,0600,0,0,0,0),1);
    expect("ordinary chmod allowed",sc(15,(long)ordinary,0644,0,0,0,0),0);
    expect("restricted chown denied",sc(16,(long)restricted,501,501,0,0,0),1);
    expect("ordinary chown allowed",sc(16,(long)ordinary,0,0,0,0,0),0);
    expect("restricted utimes denied",sc(138,(long)restricted,0,0,0,0,0),1);
    expect("ordinary utimes allowed",sc(138,(long)ordinary,0,0,0,0,0),0);
    expect("restricted setxattr denied",sc(236,(long)restricted,(long)"com.ravyn.mutation",(long)"x",1,0,0),1);
    expect("ordinary setxattr allowed",sc(236,(long)ordinary,(long)"com.ravyn.mutation",(long)"x",1,0,0),0);
    expect("restricted removexattr denied",sc(238,(long)restricted,(long)"com.ravyn.mutation",0,0,0,0),1);
    expect("ordinary removexattr allowed",sc(238,(long)ordinary,(long)"com.ravyn.mutation",0,0,0,0),0);
    namespace_checks();
    check("final restricted data and flag intact",original_intact() && flags(restricted)==RESTRICTED);
    close_fd(rfd); close_fd(ofd);
    print("RAVYN-MUTATION-CHECKS="); number(checks);
    print("RAVYN-MUTATION-FAILURES="); number(failures);
    return failures?1:0;
}
__asm__(".text\n.globl _start\n.p2align 2\n_start:\nmov x29, sp\nbl _probe_main\nmov x16, #1\nsvc #0x80\nb .\n");
