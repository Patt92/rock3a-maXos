/* Diagnostic only: inspect genuine Mach task/thread state, optionally pid_resume. */
#include <mach/mach.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <errno.h>
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    int pid=atoi(argv[1]); task_t task=MACH_PORT_NULL;
    kern_return_t kr=task_for_pid(mach_task_self(),pid,&task);
    printf("task_for_pid(%d) kr=%d port=%u\n",pid,kr,task);
    if (kr) return 1;
    task_basic_info_data_t ti; mach_msg_type_number_t n=TASK_BASIC_INFO_COUNT;
    kr=task_info(task,TASK_BASIC_INFO,(task_info_t)&ti,&n);
    printf("task_info kr=%d suspend=%d resident=%llu virtual=%llu\n",kr,ti.suspend_count,(unsigned long long)ti.resident_size,(unsigned long long)ti.virtual_size);
    thread_act_array_t threads; mach_msg_type_number_t count=0;
    kr=task_threads(task,&threads,&count);
    printf("task_threads kr=%d count=%u\n",kr,count);
    if (!kr) for (unsigned i=0;i<count;i++) {
        thread_basic_info_data_t bi; n=THREAD_BASIC_INFO_COUNT;
        kr=thread_info(threads[i],THREAD_BASIC_INFO,(thread_info_t)&bi,&n);
        printf("thread %u kr=%d run=%d suspend=%d flags=%x sleep=%d\n",i,kr,bi.run_state,bi.suspend_count,bi.flags,bi.sleep_time);
    }
    if (argc>2) { errno=0; int r=syscall(434,pid); printf("pid_resume ret=%d errno=%d\n",r,errno); }
    return 0;
}
