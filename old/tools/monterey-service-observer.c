#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
static int diagnostic_no_activity;
static void run(const char *path,const char *one,const char *two) {
    printf("OBSERVER_COMMAND_BEGIN %s %s %s\n",path,one,two);
    pid_t child=fork();
    if(child==0) { setpgid(0,0); if(diagnostic_no_activity) { setenv("ASL_DISABLE","1",1); setenv("OS_ACTIVITY_MODE","disable",1); } if(two[0]) execl(path,path,one,two,(char*)NULL); else execl(path,path,one,(char*)NULL); perror(path); _exit(127); }
    if(child<0) { perror("fork"); return; }
    int status=0,done=0;
    for(int i=0;i<50;i++) {
        pid_t got=waitpid(child,&status,WNOHANG);
        if(got==child) { done=1;break; }
        if(got<0 && errno!=EINTR) { perror("waitpid");break; }
#ifdef SERVICE_QUERY_STACK_DIAGNOSTIC
        if(i==20 && strcmp(path,"/bin/launchctl")==0 && strcmp(two,"system/com.apple.powerd")==0) {
            char argument[32];snprintf(argument,sizeof(argument),"%d",child);
            puts("OBSERVER_QUERY_STACK_DIAGNOSTIC extra_bound_seconds=5");
            run("/cores/service-stack-probe",argument,"");
        }
#endif
        usleep(100000);
    }
    if(!done) { kill(child,SIGKILL);waitpid(child,&status,0); }
    printf("OBSERVER_COMMAND_END child=%d status=%d timeout=%d\n",child,status,!done);
    fsync(STDOUT_FILENO);
}
static void emit_console_log(const char *path) {
    int console=open("/dev/console",O_WRONLY);
    if(console<0)return;
    int input=open(path,O_RDONLY);
    static const char begin[]="\nRAVYN_GRAPHICAL_GATE_OBSERVER_BEGIN\n";
    static const char end[]="\nRAVYN_GRAPHICAL_GATE_OBSERVER_END\n";
    (void)write(console,begin,sizeof(begin)-1);
    if(input>=0) {
        char buffer[1024];ssize_t n;
        while((n=read(input,buffer,sizeof(buffer)))>0) {
            ssize_t offset=0;
            while(offset<n) {
                ssize_t written=write(console,buffer+offset,(size_t)(n-offset));
                if(written<0&&errno==EINTR)continue;
                if(written<=0)goto finished;
                offset+=written;
            }
        }
    }
finished:
    (void)write(console,end,sizeof(end)-1);
    if(input>=0)close(input);
    close(console);
}
int main(int argc,char **argv) {
    const char *path=argc>1?argv[1]:"/cores/observe.txt";
    FILE *f=fopen(path,"w");if(!f){perror(path);return 1;}
    if(dup2(fileno(f),1)<0 || dup2(fileno(f),2)<0){perror("dup2");return 1;}
    fclose(f);setvbuf(stdout,NULL,_IONBF,0);
    printf("RAVYN_SERVICE_OBSERVER_ARMED pid=%d\n",getpid());fsync(1);
    if(getenv("RAVYN_LAUNCHD_FOREGROUND")) { puts("RAVYN_SERVICE_OBSERVER_FOREGROUND mode=launchd");fsync(1); }
    else if(daemon(0,1)<0){perror("daemon");return 1;}
    signal(SIGHUP,SIG_IGN);sleep(20);
    puts("RAVYN_SERVICE_OBSERVER_BEGIN");
    run("/bin/ps","-axo","pid,ppid,state,comm");
    run("/bin/ps","-wwaxo","pid,ppid,state,command");
#ifdef SERVICE_KQUEUE_DIAGNOSTIC
    run("/cores/kqueue-probe","1","");
#endif
#ifdef SERVICE_STACK_DIAGNOSTIC
    run("/cores/service-stack-probe","1","");
    run("/cores/service-stack-probe","--name","mds");
    run("/cores/service-stack-probe","--name","powerd");
    run("/cores/service-stack-probe","--name","logd");
    run("/cores/service-stack-probe","--label","com.apple.notifyd");
#endif
    run("/bin/launchctl","print","system/com.apple.powerd");
    run("/bin/launchctl","print","system/com.apple.notifyd");
    run("/bin/launchctl","print","system/com.apple.logd");
    run("/bin/launchctl","print","system/com.apple.configd");
    run("/bin/launchctl","print","system/com.apple.WindowServer");
    run("/bin/launchctl","print","system/com.apple.logind");
    run("/bin/launchctl","print","system/com.apple.opendirectoryd");
    run("/bin/launchctl","print","system/com.apple.loginwindow");
    run("/bin/launchctl","print","gui/501/com.apple.loginwindow");
    run("/bin/launchctl","print","user/501/com.apple.loginwindow");
    run("/bin/launchctl","print","gui/0");
    run("/bin/launchctl","print","user/0");
    run("/bin/sh","-c","/usr/sbin/ioreg -r -c IOFramebuffer -l");
    run("/bin/sh","-c","/usr/sbin/ioreg -p IOService -l -w0 | /usr/bin/grep -E 'IOFramebuffer|IODisplay|SVGA|IOAccelerator|Display' | /usr/bin/head -80");
    puts("RAVYN_LOGINWINDOW_KICKSTART_BEGIN");fsync(1);
    run("/bin/launchctl","kickstart","system/com.apple.loginwindow");
    run("/bin/sleep","4","");
    run("/bin/ps","-wwaxo","pid,ppid,state,command");
    run("/bin/launchctl","print","system/com.apple.loginwindow");
    run("/bin/sh","-c","/usr/bin/log show --last 2m --style compact | /usr/bin/tail -80");
#ifdef SERVICE_LOGGING_DIAGNOSTIC
    puts("OBSERVER_CHILD_ONLY_LOGGING_DIAGNOSTIC ASL_DISABLE=1 OS_ACTIVITY_MODE=disable system_logging_unchanged=1");
    diagnostic_no_activity=1;
    run("/bin/launchctl","print","system/com.apple.notifyd");
    run("/bin/launchctl","print","system/com.apple.logd");
    run("/bin/launchctl","print","system");
#endif
    run("/usr/bin/tail","-200","/private/var/log/com.apple.xpc.launchd/launchd.log");
    puts("RAVYN_SERVICE_OBSERVER_END");fsync(1);sync();emit_console_log(path);return 0;
}
