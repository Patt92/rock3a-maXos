from pathlib import Path
r=Path("/mnt/build/ravynOS");p=r/"tools/mac-v80-probe.c";s=p.read_text()
s=s.replace("#include <sys/syscall.h>","#include <sys/syscall.h>\n#include <sys/quota.h>\n#include <sys/fcntl.h>\n#include <sys/stat.h>\n#include <mach/mach.h>\n#include <IOKit/IOKitLib.h>")
insert=r'''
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
'''
s=s.replace("int main(void){",insert+"\nint main(void){")
insert=r'''
 int quota_state=0x71507150;
 errno=0;rc=(int)syscall(SYS_quotactl,"/",QCMD(Q_QUOTASTAT,USRQUOTA),424242,&quota_state);error=errno;
 opcheck("quota_deny_no_copyout",rc==-1&&error==EACCES&&quota_state==0x71507150,rc,error,&checks,&failures);
 errno=0;rc=(int)syscall(SYS_quotactl,"/",QCMD(Q_QUOTASTAT,USRQUOTA),0,&quota_state);error=errno;
 opcheck("quota_allow_boundary",rc==0||error==ENOTSUP||error==EOPNOTSUPP,rc,error,&checks,&failures);
 printf("MACV80_OBSERVE quota_state=%d\n",quota_state);
 char dir[128],from[160],to[160],fresh[160];
 snprintf(dir,sizeof(dir),"/private/tmp/ravyn-v80-ops-%d",getpid());mkdir(dir,0700);
 snprintf(from,sizeof(from),"%s/source",dir);snprintf(to,sizeof(to),"%s/target",dir);snprintf(fresh,sizeof(fresh),"%s/new",dir);
 int fd=open(from,O_CREAT|O_TRUNC|O_WRONLY,0600);if(fd>=0){write(fd,"source",6);close(fd);}
 fd=open(to,O_CREAT|O_TRUNC|O_WRONLY,0600);if(fd>=0){write(fd,"keep",4);close(fd);}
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
 io_service_t service=IOServiceGetMatchingService(kIOMasterPortDefault,IOServiceMatching("RavynMacPolicyProbe"));
 io_connect_t connection=MACH_PORT_NULL;kern_return_t kr=kIOReturnNotFound;
 if(service)kr=IOServiceOpen(service,mach_task_self(),0x7150,&connection);
 opcheck("iokit_service_open_deny",service&&kr==kIOReturnNotPermitted&&connection==MACH_PORT_NULL,kr,0,&checks,&failures);
 if(connection)IOServiceClose(connection);connection=MACH_PORT_NULL;
 if(service)kr=IOServiceOpen(service,mach_task_self(),0,&connection);
 opcheck("iokit_service_allow_boundary",service&&kr==kIOReturnUnsupported&&connection==MACH_PORT_NULL,kr,0,&checks,&failures);
 if(connection)IOServiceClose(connection);if(service)IOObjectRelease(service);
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
'''
s=s.replace(' printf("MACV80_RESULT',insert+'\n printf("MACV80_RESULT');p.write_text(s)
p=r/"tools/build-mac-v80-probe.py";s=p.read_text().replace('env=os.environ.copy();','cmd += ["-framework","IOKit","-framework","CoreFoundation"]\nenv=os.environ.copy();')
(r/"tools/build-mac-v80-operations-probe.py").write_text(s)
