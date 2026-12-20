/* Verify an OS SSE2/FXSAVE policy with real feature, #UD and context tests. */
#include <mach/mach.h>
#include <mach-o/dyld_images.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/sysctl.h>
#include <sys/wait.h>
#include <unistd.h>
static int failures;
static void check(const char *name,int passed) {
    printf("SSE2_CHECK %s %s\n",name,passed?"PASS":"FAIL");fflush(stdout);
    if (!passed) ++failures;
}
extern char ravyn_avx_expected_instruction;
static void ill(int signal,siginfo_t *info,void *context) {
    (void)context;
    _exit(signal==SIGILL && info->si_addr==&ravyn_avx_expected_instruction?42:44);
}
static void *stress(void *arg) {
    uint64_t id=(uintptr_t)arg+1;
    uint64_t input[2]={0xa978125700000000ULL^id,0x745b26cd00000000ULL^id};
    for (unsigned round=0;round<64;round++) {
        uint64_t output[2]={0,0};
        __asm__ volatile("movdqu %1, %%xmm0\n\t"
            "movl $2000000, %%ecx\n\t"
            "1: decl %%ecx\n\tjnz 1b\n\t"
            "movdqu %%xmm0, %0"
            : "=m"(output) : "m"(input) : "xmm0","ecx","cc");
        if (output[0]!=input[0] || output[1]!=input[1]) return (void *)1;
    }
    return NULL;
}
int main(void) {
    alarm(45);setbuf(stdout,NULL);
    const char *names[]={"hw.optional.sse2","hw.optional.avx1_0","hw.optional.avx2_0","hw.optional.fma","hw.optional.f16c"};
    for (unsigned i=0;i<sizeof(names)/sizeof(names[0]);i++) {
        int value=-1;size_t size=sizeof(value);
        int error=sysctlbyname(names[i],&value,&size,NULL,0);
        printf("SSE2_FEATURE %s error=%d value=%d\n",names[i],error,value);
        check(names[i],error==0 && value==(i==0?1:0));
    }
    unsigned a=1,b,c,d;
    __asm__ volatile("cpuid":"=a"(a),"=b"(b),"=c"(c),"=d"(d):"0"(a),"2"(0));
    printf("SSE2_RAW_CPUID ecx=0x%x avx=%u osxsave=%u\n",c,(c>>28)&1,(c>>27)&1);
    check("CR4_OSXSAVE_disabled",(c&(1u<<27))==0);
    struct task_dyld_info info={0};mach_msg_type_number_t count=TASK_DYLD_INFO_COUNT;
    kern_return_t kr=task_info(mach_task_self(),TASK_DYLD_INFO,(task_info_t)&info,&count);
    if (!kr && info.all_image_info_format==TASK_DYLD_ALL_IMAGE_INFO_64) {
        const struct dyld_all_image_infos *images=(const void *)(uintptr_t)info.all_image_info_addr;
        printf("SSE2_CACHE_UUID ");
        for (unsigned i=0;i<16;i++) printf("%02x",(unsigned char)images->sharedCacheUUID[i]);
        putchar('\n');
    } else check("cache_metadata",0);
    pid_t child=fork();
    if (child==0) {
        struct sigaction sa={0};sa.sa_sigaction=ill;sa.sa_flags=SA_SIGINFO;
        sigemptyset(&sa.sa_mask);if (sigaction(SIGILL,&sa,NULL)) _exit(45);
        __asm__ volatile(".globl _ravyn_avx_expected_instruction\n"
            "_ravyn_avx_expected_instruction:\n.byte 0xc5,0xfc,0x57,0xc0");
        _exit(43);
    }
    int status=0;
    if (child>0) waitpid(child,&status,0);
    check("actual_AVX_instruction_traps",child>0 && WIFEXITED(status) && WEXITSTATUS(status)==42);
    pthread_t threads[8];unsigned created=0;
    for (unsigned i=0;i<8;i++) {
        if (pthread_create(&threads[i],NULL,stress,(void *)(uintptr_t)i)) break;
        created++;
    }
    int valid=created==8;
    for (unsigned i=0;i<created;i++) {
        void *result=(void *)1;
        if (pthread_join(threads[i],&result) || result) valid=0;
    }
    check("8_thread_SSE2_preemption_preserves_registers",valid);
    printf("SSE2_FPU_NATIVE_%s failures=%d\n",failures?"FAIL":"PASS",failures);
    return failures?1:0;
}
