/* Observe native csops/audit identity and genuine libxpc DER entitlement parsing. */
#include <mach/mach.h>
#include <mach/task_info.h>
#include <arpa/inet.h>
#include <errno.h>
#include <dlfcn.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern int csops_audittoken(pid_t,unsigned int,void *,size_t,audit_token_t *);
extern int csops(pid_t,unsigned int,void *,size_t);
int main(int argc,char **argv) {
    setbuf(stdout,NULL);if(argc!=2)return 64;int pid=atoi(argv[1]);task_t task=0;
    kern_return_t k=task_for_pid(mach_task_self(),pid,&task);if(k){printf("DER_PROBE task kr=%u\n",k);return 1;}
    audit_token_t token={0};mach_msg_type_number_t n=TASK_AUDIT_TOKEN_COUNT;
    k=task_info(task,TASK_AUDIT_TOKEN,(task_info_t)&token,&n);mach_port_deallocate(mach_task_self(),task);
    if(k){printf("DER_PROBE token kr=%u\n",k);return 1;}
    printf("DER_PROBE pid=%d token_pid=%u version=%u\n",pid,token.val[5],token.val[7]);
    unsigned char *der=NULL;unsigned der_length=0;int passed=1;
    for(unsigned op=7;op<=16;op+=9){
        uint32_t h[2]={0};errno=0;int rc=csops_audittoken(pid,op,h,8,&token);int error=errno;unsigned length=ntohl(h[1]);
        printf("DER_PROBE header op=%u rc=%d errno=%d magic=0x%x length=%u\n",op,rc,error,ntohl(h[0]),length);
        if(rc!=-1 || error!=ERANGE || length<=8 || length>1048576){passed=0;continue;}
        unsigned char *blob=calloc(1,length);if(!blob)return 1;errno=0;
        rc=csops_audittoken(pid,op,blob,length,&token);memcpy(h,blob,8);
        printf("DER_PROBE blob op=%u rc=%d errno=%d magic=0x%x length=%u\n",op,rc,errno,ntohl(h[0]),ntohl(h[1]));
        if(rc || ntohl(h[1])!=length || ntohl(h[0])!=(op==7?0xfade7171U:0xfade7172U))passed=0;
        if(op==16){der=blob;der_length=length;}else free(blob);
    }
    audit_token_t bad=token;bad.val[7]++;uint32_t h[2]={0};errno=0;
    int rc=csops_audittoken(pid,16,h,8,&bad),error=errno;
    printf("DER_PROBE stale_token rc=%d errno=%d\n",rc,error);if(rc!=-1 || error!=ESRCH)passed=0;
    errno=0;rc=csops_audittoken(pid,16,h,7,&token);error=errno;
    printf("DER_PROBE short_buffer rc=%d errno=%d\n",rc,error);if(rc!=-1 || error!=ERANGE)passed=0;
    void *(*copy)(const char *,audit_token_t *)=dlsym(RTLD_DEFAULT,"xpc_copy_entitlement_for_token");
    bool (*getbool)(void *,const char *)=dlsym(RTLD_DEFAULT,"xpc_dictionary_get_bool");
    void (*release)(void *)=dlsym(RTLD_DEFAULT,"xpc_release");
    if(!copy)copy=dlsym(RTLD_DEFAULT,"_xpc_copy_entitlement_for_token");
    void *ent=copy?copy(NULL,&token):NULL;int admin=ent&&getbool?getbool(ent,"com.apple.private.hid.client.admin"):0;
    printf("DER_PROBE libxpc copy_found=%d object=%p hid_admin=%d der_bytes=%u\n",copy!=NULL,ent,admin,der_length);
    if(!ent || !admin)passed=0;if(ent&&release)release(ent);free(der);
    printf("DER_PROBE result=%s\n",passed?"PASS":"FAIL");return passed?0:1;
}
