#include <mach/mach.h>
#include <mach/task_policy.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static int failures;
static void check(const char *what,kern_return_t actual,kern_return_t expected){printf("RENDER_PORT %s actual=%u expected=%u %s\n",what,actual,expected,actual==expected?"PASS":"FAIL");if(actual!=expected)failures++;}
static kern_return_t construct(mach_port_t interval,mach_port_t *port,uint32_t extra){
 mach_port_options_t options={0};options.flags=0x293|extra;options.mpl.mpl_qlimit=1024;options.reserved[0]=interval;
 return mach_port_construct(mach_task_self(),&options,0x524156594e545247ULL,port);
}
int main(void){
 setbuf(stdout,NULL);mach_port_t port=MACH_PORT_NULL;kern_return_t k;
 task_category_policy_data_t original={0};mach_msg_type_number_t count=TASK_CATEGORY_POLICY_COUNT;boolean_t defaults=FALSE;
 k=task_policy_get(mach_task_self(),TASK_CATEGORY_POLICY,(task_policy_t)&original,&count,&defaults);check("get_original_role",k,KERN_SUCCESS);if(k)return 1;
 k=construct(MACH_PORT_NULL,&port,0);check("ordinary_role_denied",k,KERN_DENIED);
 task_category_policy_data_t graphics={TASK_GRAPHICS_SERVER};
 k=task_policy_set(mach_task_self(),TASK_CATEGORY_POLICY,(task_policy_t)&graphics,TASK_CATEGORY_POLICY_COUNT);check("root_set_graphics_role",k,KERN_SUCCESS);if(k)return 1;
 k=construct(MACH_PORT_NULL,&port,0);check("graphics_null_interval_rejected",k,KERN_INVALID_ARGUMENT);
 mach_port_t wrong=0;mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&wrong);mach_port_insert_right(mach_task_self(),wrong,wrong,MACH_MSG_TYPE_MAKE_SEND);
 k=construct(wrong,&port,0);check("wrong_kobject_rejected",k,KERN_INVALID_ARGUMENT);mach_port_destroy(mach_task_self(),wrong);
 int (*create)(void **,uint32_t)=dlsym(RTLD_DEFAULT,"work_interval_create");
 int (*copy_port)(void *,mach_port_t *)=dlsym(RTLD_DEFAULT,"work_interval_copy_port");
 int (*destroy)(void *)=dlsym(RTLD_DEFAULT,"work_interval_destroy");
 if(!create||!copy_port||!destroy){puts("RENDER_PORT missing native work-interval API");return 1;}
 for(unsigned i=0;i<2;i++){
  void *interval=NULL;mach_port_t wi=0;errno=0;int rc=create(&interval,1|(i?0x20000000:0));int error=errno;printf("RENDER_PORT interval_create type=%u rc=%d errno=%d handle=%p\n",i,rc,error,interval);
  if(rc){if(rc==-1&&error==EPERM){puts("RENDER_PORT unentitled_interval_creation_denied PASS; positive render-port path requires genuine WindowServer");}else failures++;continue;}rc=copy_port(interval,&wi);printf("RENDER_PORT interval_copy_port rc=%d port=0x%x\n",rc,wi);
  if(rc){failures++;destroy(interval);continue;}
  k=construct(wi,&port,0);check(i?"real_render_interval_accepted":"default_interval_rejected",k,i?KERN_SUCCESS:KERN_INVALID_ARGUMENT);
  if(k==KERN_SUCCESS){check("guarded_port_destruct",mach_port_destruct(mach_task_self(),port,-1,0x524156594e545247ULL),KERN_SUCCESS);}
  k=construct(wi,&port,0x800);check("conflicting_label_flags_rejected",k,KERN_INVALID_ARGUMENT);
  mach_port_deallocate(mach_task_self(),wi);destroy(interval);
 }
 check(original.role==TASK_UNSPECIFIED?"unspecified_role_not_settable":"restore_original_role",task_policy_set(mach_task_self(),TASK_CATEGORY_POLICY,(task_policy_t)&original,TASK_CATEGORY_POLICY_COUNT),original.role==TASK_UNSPECIFIED?KERN_INVALID_ARGUMENT:KERN_SUCCESS);
 printf("RENDER_PORT result=%s failures=%d\n",failures?"FAIL":"PASS",failures);return failures?1:0;
}
