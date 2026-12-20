from pathlib import Path
r=Path("/mnt/build/ravynOS");p=r/"tools/mac-v80-probe.c";s=p.read_text().replace("#include <sys/stat.h>","#include <sys/stat.h>\n#include <sys/wait.h>")
helpers=r'''
static uint32_t raw_mach_trap(unsigned number,uintptr_t arg){
 register uint64_t result __asm__("rax")=UINT64_C(0x1000000)|number;
 __asm__ volatile("syscall":"+a"(result):"D"(arg):"rcx","r11","memory","cc");
 return (uint32_t)result;
}
static int filter_cmd(int number,void *arg){errno=0;return (int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",number,arg);}
'''
s=s.replace("int main(void){",helpers+r'''
int main(int argc,char **argv){
 if(argc>1&&strcmp(argv[1],"--filter-exec-child")==0){return raw_mach_trap(33,0)==KERN_NO_ACCESS?0:91;}
''')
insert=r'''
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
'''
s=s.replace(' printf("MACV80_RESULT',insert+'\n printf("MACV80_RESULT');p.write_text(s)
s=(r/"tools/build-mac-v80-telemetry-probe.py").read_text();(r/"tools/build-monterey-mach-filter-probe.py").write_text(s)
