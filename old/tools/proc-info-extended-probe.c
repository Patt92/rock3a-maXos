#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
/* XNU 8020 layout; idversion occupies the formerly reserved 8-byte slot. */
struct proc_uniqidentifierinfo {
    uint8_t p_uuid[16];
    uint64_t p_uniqueid, p_puniqueid;
    int32_t p_idversion;
    uint32_t p_reserve2;
    uint64_t p_reserve3, p_reserve4;
};
_Static_assert(sizeof(struct proc_uniqidentifierinfo)==56,"identity ABI size");
#include <unistd.h>
static int failures,checks;
static long extended(int pid, uint32_t flags, uint64_t id, int flavor, void *buf, int size) {
    return syscall(545, 2, pid, flavor, flags, id, (uint64_t)0, buf, size);
}
static void check(const char *name,int pid,uint32_t flags,uint64_t id,int flavor,void *buf,int size,int expected_error) {
    errno=0;long rc=extended(pid,flags,id,flavor,buf,size);int error=errno;
    int ok=expected_error ? rc==-1 && error==expected_error : rc==(long)sizeof(struct proc_uniqidentifierinfo);
    checks++;failures+=!ok;
    printf("PROCINFO_TEST %s rc=%ld errno=%d pass=%d\n",name,rc,error,ok);
}
int main(void) {
    struct proc_uniqidentifierinfo legacy={0},result={0};
    errno=0;long n=syscall(336,2,getpid(),17,(uint64_t)0,&legacy,(int)sizeof(legacy));
    int ok=n==(long)sizeof(legacy);checks++;failures+=!ok;
    printf("PROCINFO_TEST legacy_identity rc=%ld errno=%d unique=%llu version=%d pass=%d\n",n,errno,(unsigned long long)legacy.p_uniqueid,legacy.p_idversion,ok);
    if(!ok) return 1;
    check("no_flags",getpid(),0,0,17,&result,sizeof(result),0);
    ok=result.p_uniqueid==legacy.p_uniqueid && result.p_idversion==legacy.p_idversion;
    checks++;failures+=!ok;printf("PROCINFO_TEST legacy_identity_preserved pass=%d\n",ok);
    check("matching_uniqueid",getpid(),2,legacy.p_uniqueid,17,&result,sizeof(result),0);
    check("matching_idversion",getpid(),1,legacy.p_idversion,17,&result,sizeof(result),0);
    check("wrong_uniqueid",getpid(),2,legacy.p_uniqueid+1,17,&result,sizeof(result),ESRCH);
    check("wrong_idversion",getpid(),1,(uint64_t)legacy.p_idversion+1,17,&result,sizeof(result),ESRCH);
    check("mutually_exclusive_flags",getpid(),3,0,17,&result,sizeof(result),EINVAL);
    check("missing_pid",INT_MAX,0,0,17,&result,sizeof(result),ESRCH);
    check("short_buffer",getpid(),0,0,17,&result,1,ENOMEM);
    check("bad_pointer",getpid(),0,0,17,(void*)1,sizeof(result),EFAULT);
    check("unknown_flavor",getpid(),0,0,INT_MAX,&result,sizeof(result),EINVAL);
    printf("PROCINFO_RESULT checks=%d failures=%d\n",checks,failures);
    return failures?1:0;
}
