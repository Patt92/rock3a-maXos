#include <errno.h>
#include <sys/attr.h>
#include <sys/syscall.h>
#include <sys/quota.h>
#include <sys/fcntl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <mach/mach.h>
#include <dlfcn.h>
/* Exact user IOKitLib prototypes from pinned Kernel/IOKitUser/IOKitLib.h.
 * Runtime-load the genuine guest framework; lab SDK lacks its public headers. */
typedef mach_port_t io_service_t;
typedef mach_port_t io_connect_t;
struct __CFDictionary;
static struct __CFDictionary *(*IOServiceMatching)(const char *);
static io_service_t (*IOServiceGetMatchingService)(mach_port_t,const struct __CFDictionary *);
static kern_return_t (*IOServiceOpen)(io_service_t,task_port_t,uint32_t,io_connect_t *);
static kern_return_t (*IOServiceClose)(io_connect_t);
static kern_return_t (*IOObjectRelease)(mach_port_t);
#define kIOMasterPortDefault MACH_PORT_NULL
#define kIOReturnNotFound ((kern_return_t)0xe00002f0)
#define kIOReturnNotPermitted ((kern_return_t)0xe00002e2)
#define kIOReturnUnsupported ((kern_return_t)0xe00002c7)

#include <string.h>
#include <signal.h>
#include <stdio.h>
#include <unistd.h>
static volatile sig_atomic_t usr1,usr2,winch;
static void received(int n){if(n==SIGUSR1)usr1++;if(n==SIGUSR2)usr2++;if(n==SIGWINCH)winch++;}

static void opcheck(const char *name,int pass,long rc,int error,int *checks,int *failures){
 (*checks)++;*failures+=!pass;printf("MACV80_TEST %s rc=%ld errno=%d pass=%d\n",name,rc,error,pass);
}
static int file_is(const char *path,const char *text){
 char buf[32]={0};int fd=open(path,O_RDONLY);if(fd<0)return 0;
 ssize_t n=read(fd,buf,sizeof(buf));close(fd);return n==(ssize_t)strlen(text)&&memcmp(buf,text,(size_t)n)==0;
}
static int own_task_present(processor_set_t ps){
 task_array_t tasks=0;mach_msg_type_number_t n=0;int found=0;
 kern_return_t kr=processor_set_tasks(ps,&tasks,&n);if(kr!=KERN_SUCCESS)return -1;
 for(mach_msg_type_number_t i=0;i<n;i++){int pid=-1;if(pid_for_task(tasks[i],&pid)==KERN_SUCCESS&&pid==getpid())found=1;mach_port_deallocate(mach_task_self(),tasks[i]);}
 if(tasks)vm_deallocate(mach_task_self(),(vm_address_t)tasks,n*sizeof(mach_port_t));
 return found;
}


__attribute__((noinline)) static long request_deep_telemetry(unsigned depth){
 volatile unsigned keep=depth;
 long rc=depth?request_deep_telemetry(depth-1):syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",720,(void *)0);
 __asm__ volatile("" : : "r"(keep) : "memory");return rc;
}


static uint32_t raw_mach_trap(unsigned number,uintptr_t arg){
 register uint64_t result __asm__("rax")=UINT64_C(0x1000000)|number;
 __asm__ volatile("syscall":"+a"(result):"D"(arg):"rcx","r11","memory","cc");
 return (uint32_t)result;
}
static int filter_cmd(int number,void *arg){errno=0;return (int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",number,arg);}

int main(int argc,char **argv){
 if(argc>1&&strcmp(argv[1],"--filter-exec-child")==0){return raw_mach_trap(33,0)==KERN_NO_ACCESS?0:91;}

 setvbuf(stdout,0,_IONBF,0);signal(SIGUSR1,received);signal(SIGUSR2,received);signal(SIGWINCH,received);
 int failures=0,checks=0,rc,error,pass;
 errno=0;rc=kill(getpid(),SIGUSR1);error=errno;usleep(100000);
 pass=rc==-1&&error==EPERM&&usr1==0;checks++;failures+=!pass;
 printf("MACV80_TEST modern_deny rc=%d errno=%d delivered=%d pass=%d\n",rc,error,usr1,pass);
 errno=0;rc=kill(getpid(),SIGUSR2);error=errno;usleep(100000);
 pass=rc==-1&&error==EPERM&&usr2==0;checks++;failures+=!pass;
 printf("MACV80_TEST legacy_deny rc=%d errno=%d delivered=%d pass=%d\n",rc,error,usr2,pass);
 errno=0;rc=kill(getpid(),SIGWINCH);error=errno;usleep(100000);
 pass=rc==0&&winch==1;checks++;failures+=!pass;
 printf("MACV80_TEST allowed_delivery rc=%d errno=%d delivered=%d pass=%d\n",rc,error,winch,pass);
 errno=0;rc=kill(getpid(),0);error=errno;pass=rc==0;checks++;failures+=!pass;
 printf("MACV80_TEST allowed_signal0 rc=%d errno=%d pass=%d\n",rc,error,pass);

 struct attrlist attrs;unsigned char result[256];
 memset(&attrs,0,sizeof(attrs));attrs.bitmapcount=ATTR_BIT_MAP_COUNT;attrs.commonattr=ATTR_CMN_OBJTYPE;
 errno=0;rc=getattrlist("/bin/echo",&attrs,result,sizeof(result),FSOPT_NOFOLLOW);error=errno;
 pass=rc==-1&&error==EACCES;checks++;failures+=!pass;
 printf("MACV80_TEST getattr_modern_deny rc=%d errno=%d pass=%d\n",rc,error,pass);
 attrs.commonattr=ATTR_CMN_FILEID;
 errno=0;rc=getattrlist("/bin/echo",&attrs,result,sizeof(result),0);error=errno;
 pass=rc==-1&&error==EPERM;checks++;failures+=!pass;
 printf("MACV80_TEST getattr_legacy_deny rc=%d errno=%d pass=%d\n",rc,error,pass);
 attrs.commonattr=ATTR_CMN_OBJTYPE;
 errno=0;rc=getattrlist("/bin/echo",&attrs,result,sizeof(result),0);error=errno;
 pass=rc==0;checks++;failures+=!pass;
 printf("MACV80_TEST getattr_allow rc=%d errno=%d pass=%d\n",rc,error,pass);


 int effects=-1;
 errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",700,&effects);error=errno;
 pass=rc==0&&effects==0;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_initial rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 effects=-1;errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",701,&effects);error=errno;
 pass=rc==-1&&error==EACCES&&effects==-1;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_deny rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 effects=-1;errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",700,&effects);error=errno;
 pass=rc==0&&effects==0;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_denied_no_side_effect rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 effects=-1;errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",702,&effects);error=errno;
 pass=rc==0&&effects==1;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_allow_effect rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_nonexistent_policy",703,&effects);error=errno;
 pass=rc==-1&&error==EACCES;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_auth_before_lookup rc=%d errno=%d pass=%d\n",rc,error,pass);


 int quota_state=0x71507150;
 errno=0;rc=(int)syscall(SYS_quotactl,"/",QCMD(Q_QUOTASTAT,USRQUOTA),424242,&quota_state);error=errno;
 opcheck("quota_deny_no_copyout",rc==-1&&error==EACCES&&quota_state==0x71507150,rc,error,&checks,&failures);
 errno=0;rc=(int)syscall(SYS_quotactl,"/",QCMD(Q_QUOTASTAT,USRQUOTA),0,&quota_state);error=errno;
 opcheck("quota_allow_boundary",rc==0||error==ENOTSUP||error==EOPNOTSUPP,rc,error,&checks,&failures);
 printf("MACV80_OBSERVE quota_state=%d\n",quota_state);
 char dir[128],from[160],to[160],fresh[160];
 snprintf(dir,sizeof(dir),"/cores/ravyn-v80-ops-%d",getpid());mkdir(dir,0700);
 snprintf(from,sizeof(from),"%s/source",dir);snprintf(to,sizeof(to),"%s/target",dir);snprintf(fresh,sizeof(fresh),"%s/new",dir);
 int fd=open(from,O_CREAT|O_TRUNC|O_WRONLY,0600);if(fd>=0){write(fd,"source",6);close(fd);}
 fd=open(to,O_CREAT|O_TRUNC|O_WRONLY,0600);if(fd>=0){write(fd,"keep",4);close(fd);}
 opcheck("copyfile_fixture_setup",file_is(from,"source")&&file_is(to,"keep"),0,errno,&checks,&failures);
 errno=0;rc=(int)syscall(SYS_copyfile,from,to,0600,CPF_OVERWRITE);error=errno;
 opcheck("copyfile_deny_preserves_both",rc==-1&&error==EACCES&&file_is(from,"source")&&file_is(to,"keep"),rc,error,&checks,&failures);
 errno=0;rc=(int)syscall(SYS_copyfile,from,fresh,0600,0);error=errno;
 opcheck("copyfile_allow_boundary",(rc==0&&file_is(fresh,"source"))||(rc==-1&&(error==ENOTSUP||error==EOPNOTSUPP)),rc,error,&checks,&failures);
 unlink(from);unlink(to);unlink(fresh);rmdir(dir);
 errno=0;rc=(int)syscall(SYS_necp_open,2);error=errno;
 opcheck("necp_open_deny",rc==-1&&error==EACCES,rc,error,&checks,&failures);
 if(rc>=0)close(rc);
 errno=0;int necp=(int)syscall(SYS_necp_open,0);error=errno;
 opcheck("necp_open_allow",necp>=0,necp,error,&checks,&failures);
 if(necp>=0){
  errno=0;rc=(int)syscall(SYS_necp_client_action,necp,1,(void *)0,0,(void *)1,1);error=errno;
  opcheck("necp_action_deny_before_copyin",rc==-1&&error==EACCES,rc,error,&checks,&failures);
  errno=0;rc=(int)syscall(SYS_necp_client_action,necp,0x7150,(void *)0,0,(void *)0,0);error=errno;
  opcheck("necp_action_allow_reaches_validation",rc==-1&&error==EINVAL,rc,error,&checks,&failures);
  close(necp);
 }else{opcheck("necp_action_deny_before_copyin",0,-1,error,&checks,&failures);opcheck("necp_action_allow_reaches_validation",0,-1,error,&checks,&failures);}
 errno=0;rc=(int)syscall(SYS_memorystatus_control,0x7150,getpid(),0,(void *)0,0);error=errno;
 opcheck("memorystatus_deny",rc==-1&&error==EACCES,rc,error,&checks,&failures);
 errno=0;rc=(int)syscall(SYS_memorystatus_control,0x7151,getpid(),0,(void *)0,0);error=errno;
 opcheck("memorystatus_allow_reaches_validation",rc==-1&&error==EINVAL,rc,error,&checks,&failures);
 void *iokit=dlopen("/System/Library/Frameworks/IOKit.framework/IOKit",RTLD_NOW|RTLD_LOCAL);
#define RESOLVE(name) do{void *sym=iokit?dlsym(iokit,#name):0;memcpy(&name,&sym,sizeof(name));}while(0)
 RESOLVE(IOServiceMatching);RESOLVE(IOServiceGetMatchingService);RESOLVE(IOServiceOpen);RESOLVE(IOServiceClose);RESOLVE(IOObjectRelease);
 io_service_t service=IOServiceMatching&&IOServiceGetMatchingService&&IOServiceOpen&&IOServiceClose&&IOObjectRelease?IOServiceGetMatchingService(kIOMasterPortDefault,IOServiceMatching("RavynMacPolicyProbe")):MACH_PORT_NULL;
 io_connect_t connection=MACH_PORT_NULL;kern_return_t kr=kIOReturnNotFound;
 if(service)kr=IOServiceOpen(service,mach_task_self(),0x7150,&connection);
 opcheck("iokit_service_open_deny",service&&kr==kIOReturnNotPermitted&&connection==MACH_PORT_NULL,kr,0,&checks,&failures);
 if(connection)IOServiceClose(connection);connection=MACH_PORT_NULL;
 if(service)kr=IOServiceOpen(service,mach_task_self(),0,&connection);
 opcheck("iokit_service_allow_boundary",service&&kr==kIOReturnUnsupported&&connection==MACH_PORT_NULL,kr,0,&checks,&failures);
 if(connection)IOServiceClose(connection);if(service)IOObjectRelease(service);if(iokit)dlclose(iokit);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",710,(void *)0);
 opcheck("task_gate_enable",rc==0,rc,errno,&checks,&failures);
 mach_port_t taskport=123;
 errno=0;rc=(int)syscall(539,mach_task_self(),getpid(),&taskport);error=errno;
 opcheck("task_read_flavor_deny",rc==-1&&error==EPERM&&taskport==MACH_PORT_NULL,rc,error,&checks,&failures);
 if(MACH_PORT_VALID(taskport)&&taskport!=123)mach_port_deallocate(mach_task_self(),taskport);
 taskport=MACH_PORT_NULL;kr=task_for_pid(mach_task_self(),getpid(),&taskport);
 opcheck("task_control_allowed_while_read_denied",kr==KERN_SUCCESS&&MACH_PORT_VALID(taskport),kr,0,&checks,&failures);
 if(MACH_PORT_VALID(taskport))mach_port_deallocate(mach_task_self(),taskport);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",711,(void *)0);
 opcheck("task_gate_disable",rc==0,rc,errno,&checks,&failures);
 taskport=MACH_PORT_NULL;errno=0;rc=(int)syscall(539,mach_task_self(),getpid(),&taskport);error=errno;
 opcheck("task_read_flavor_allow",rc==0&&MACH_PORT_VALID(taskport),rc,error,&checks,&failures);
 if(MACH_PORT_VALID(taskport))mach_port_deallocate(mach_task_self(),taskport);
 processor_set_name_t psname=MACH_PORT_NULL;processor_set_t ps=MACH_PORT_NULL;
 kr=processor_set_default(mach_host_self(),&psname);
 if(kr==KERN_SUCCESS)kr=host_processor_set_priv(mach_host_self(),psname,&ps);
 int present=kr==KERN_SUCCESS?own_task_present(ps):-1;
 opcheck("task_expose_allow",present==1,present,kr,&checks,&failures);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",712,(void *)0);
 present=kr==KERN_SUCCESS?own_task_present(ps):-1;
 opcheck("task_expose_deny_filters_own_task",rc==0&&present==0,present,kr,&checks,&failures);
 (void)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",711,(void *)0);
 if(MACH_PORT_VALID(ps))mach_port_deallocate(mach_task_self(),ps);
 if(MACH_PORT_VALID(psname))mach_port_deallocate(mach_task_self(),psname);


 int tel[4]={0};
 errno=0;rc=(int)request_deep_telemetry(0);error=errno;
 opcheck("telemetry_schedule",rc==0,rc,error,&checks,&failures);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",721,tel);
 opcheck("telemetry_real_record",rc==0&&tel[0]>=1&&tel[1]==tel[0]&&tel[2]==0&&tel[3]>0,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE telemetry callbacks=%d valid=%d errors=%d maxframes=%d\n",tel[0],tel[1],tel[2],tel[3]);
 int before=tel[0];
 errno=0;rc=(int)request_deep_telemetry(200);error=errno;
 opcheck("telemetry_deep_schedule",rc==0,rc,error,&checks,&failures);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",721,tel);
 opcheck("telemetry_over128_frames",rc==0&&tel[0]>before&&tel[1]==tel[0]&&tel[2]==0&&tel[3]>128,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE telemetry callbacks=%d valid=%d errors=%d maxframes=%d\n",tel[0],tel[1],tel[2],tel[3]);


 int filter_stats[8]={0};
 rc=filter_cmd(730,filter_stats);
 opcheck("filter_registration_transaction",rc==0&&filter_stats[0]>=16&&filter_stats[1]==0&&filter_stats[2]==128&&filter_stats[3]>0,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE filter_setup checks=%d failures=%d mach_count=%d kobj_count=%d\n",filter_stats[0],filter_stats[1],filter_stats[2],filter_stats[3]);
 rc=filter_cmd(740,0);
 opcheck("filter_invalid_masks_rejected",rc==0,rc,errno,&checks,&failures);
 semaphore_t sem=MACH_PORT_NULL;kr=semaphore_create(mach_task_self(),&sem,SYNC_POLICY_FIFO,0);
 opcheck("filter_semaphore_fixture",kr==KERN_SUCCESS,kr,0,&checks,&failures);
 rc=filter_cmd(731,0);opcheck("filter_mach_install",rc==0,rc,errno,&checks,&failures);
 (void)filter_cmd(735,0);
 uint32_t traprc=raw_mach_trap(33,sem);
 opcheck("filter_mach_status_deny",traprc==KERN_NO_ACCESS,traprc,0,&checks,&failures);
 mach_timespec_t zero={0,0};kr=semaphore_timedwait(sem,zero);
 opcheck("filter_denied_signal_no_effect",kr==KERN_OPERATION_TIMED_OUT,kr,0,&checks,&failures);
 traprc=raw_mach_trap(29,0);
 opcheck("filter_port_trap_deny_null",traprc==MACH_PORT_NULL,traprc,0,&checks,&failures);
 if(MACH_PORT_VALID(traprc))mach_port_deallocate(mach_task_self(),traprc);
 (void)filter_cmd(736,0);
 traprc=raw_mach_trap(33,sem);
 opcheck("filter_mach_status_allow",traprc==KERN_SUCCESS,traprc,0,&checks,&failures);
 kr=semaphore_timedwait(sem,zero);
 opcheck("filter_allowed_signal_real_effect",kr==KERN_SUCCESS,kr,0,&checks,&failures);
 traprc=raw_mach_trap(29,0);
 opcheck("filter_port_trap_allow",MACH_PORT_VALID(traprc),traprc,0,&checks,&failures);
 if(MACH_PORT_VALID(traprc))mach_port_deallocate(mach_task_self(),traprc);
 (void)filter_cmd(735,0);(void)filter_cmd(741,0);
 (void)filter_cmd(739,filter_stats);int mach_evals_before=filter_stats[4];
 traprc=raw_mach_trap(29,0);
 (void)filter_cmd(739,filter_stats);
 opcheck("filter_mach_fast_allow_bit",MACH_PORT_VALID(traprc)&&filter_stats[4]==mach_evals_before,traprc,0,&checks,&failures);
 if(MACH_PORT_VALID(traprc))mach_port_deallocate(mach_task_self(),traprc);
 pid_t child=fork();int child_status=-1;
 if(child==0)_exit(raw_mach_trap(33,0)==KERN_NO_ACCESS?0:92);
 pid_t waited=child>0?waitpid(child,&child_status,0):-1;
 opcheck("filter_fork_inherits_mask",waited==child&&child>0&&WIFEXITED(child_status)&&WEXITSTATUS(child_status)==0,child_status,0,&checks,&failures);
 child=fork();child_status=-1;
 if(child==0){execl(argv[0],argv[0],"--filter-exec-child",(char *)0);_exit(127);}
 waited=child>0?waitpid(child,&child_status,0):-1;
 opcheck("filter_exec_inherits_mask",waited==child&&child>0&&WIFEXITED(child_status)&&WEXITSTATUS(child_status)==0,child_status,0,&checks,&failures);
 rc=filter_cmd(732,0);opcheck("filter_mach_clear",rc==0,rc,errno,&checks,&failures);
 if(MACH_PORT_VALID(sem))semaphore_destroy(mach_task_self(),sem);
 mach_port_t host=mach_host_self();
 rc=filter_cmd(733,0);opcheck("filter_kobj_install",rc==0,rc,errno,&checks,&failures);
 host_basic_info_data_t basic,untouched;memset(&basic,0xa5,sizeof(basic));memcpy(&untouched,&basic,sizeof(basic));
 mach_msg_type_number_t info_count=HOST_BASIC_INFO_COUNT;
 kr=host_info(host,HOST_BASIC_INFO,(host_info_t)&basic,&info_count);
 opcheck("filter_kobj_deny_preserves_output",kr==KERN_NO_ACCESS&&memcmp(&basic,&untouched,sizeof(basic))==0,kr,0,&checks,&failures);
 (void)filter_cmd(736,0);memset(&basic,0,sizeof(basic));info_count=HOST_BASIC_INFO_COUNT;
 kr=host_info(host,HOST_BASIC_INFO,(host_info_t)&basic,&info_count);
 opcheck("filter_kobj_allow_real_reply",kr==KERN_SUCCESS&&basic.max_cpus>=1,kr,0,&checks,&failures);
 (void)filter_cmd(735,0);(void)filter_cmd(737,0);
 (void)filter_cmd(739,filter_stats);int kobj_evals_before=filter_stats[5];
 info_count=HOST_BASIC_INFO_COUNT;kr=host_info(host,HOST_BASIC_INFO,(host_info_t)&basic,&info_count);
 (void)filter_cmd(739,filter_stats);
 opcheck("filter_kobj_fast_allow_bit",kr==KERN_SUCCESS&&filter_stats[5]==kobj_evals_before,kr,0,&checks,&failures);
 (void)filter_cmd(738,0);
 kernel_version_t version;memset(version,0xa5,sizeof(version));
 kr=host_kernel_version(host,version);
 opcheck("filter_unmapped_kobj_fails_closed",kr==KERN_NO_ACCESS,kr,0,&checks,&failures);
 rc=filter_cmd(734,0);opcheck("filter_kobj_clear",rc==0,rc,errno,&checks,&failures);
 info_count=HOST_BASIC_INFO_COUNT;kr=host_info(host,HOST_BASIC_INFO,(host_info_t)&basic,&info_count);
 opcheck("filter_clear_restores_default",kr==KERN_SUCCESS,kr,0,&checks,&failures);
 (void)filter_cmd(739,filter_stats);
 opcheck("filter_callbacks_observed",filter_stats[4]>=5&&filter_stats[5]>=2&&filter_stats[1]==0,filter_stats[4],filter_stats[5],&checks,&failures);
 printf("MACV80_OBSERVE filter_final setup=%d failures=%d mach_evals=%d kobj_evals=%d\n",filter_stats[0],filter_stats[1],filter_stats[4],filter_stats[5]);
 if(MACH_PORT_VALID(host))mach_port_deallocate(mach_task_self(),host);
 (void)filter_cmd(732,0);(void)filter_cmd(734,0);(void)filter_cmd(736,0);


 int donor_mapping[4]={0};rc=filter_cmd(742,donor_mapping);
 opcheck("filter_donor_mapping_audit",rc==0&&donor_mapping[0]==365&&donor_mapping[1]+donor_mapping[2]==365&&donor_mapping[3]==0,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE donor_mapping entries=%d mapped=%d missing=%d unexpected=%d\n",donor_mapping[0],donor_mapping[1],donor_mapping[2],donor_mapping[3]);

 int allocator_results[4]={0};rc=filter_cmd(750,allocator_results);
 opcheck("real_iokit_allocators",rc==0&&allocator_results[0]>500&&allocator_results[1]==0&&allocator_results[2]==66&&allocator_results[3]==17,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE allocators checks=%d failures=%d fixed=%d variable=%d\n",allocator_results[0],allocator_results[1],allocator_results[2],allocator_results[3]);
 printf("MACV80_RESULT checks=%d failures=%d\n",checks,failures);return failures?1:0;
}
