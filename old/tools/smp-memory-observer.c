/* Read-only process footprint and guest free-memory observer. */
#include <libproc.h>
#include <mach/mach.h>
#include <mach/mach_host.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    int seconds = argc > 1 ? atoi(argv[1]) : 180;
    if (seconds < 1 || seconds > 3600) return 2;
    int cap = -1;
    unsigned long long memory = 0;
    size_t size = sizeof(cap);
    sysctlbyname("kern.max_task_pmem", &cap, &size, NULL, 0);
    size = sizeof(memory);
    sysctlbyname("hw.memsize", &memory, &size, NULL, 0);
    printf("SMP-MEM-POLICY max_task_pmem_mb=%d guest_memory_bytes=%llu\n", cap, memory);
    for (int elapsed = 0; elapsed <= seconds; elapsed += 5) {
        vm_statistics64_data_t vm;
        mach_msg_type_number_t count = HOST_VM_INFO64_COUNT;
        memset(&vm, 0, sizeof(vm));
        kern_return_t kr = host_statistics64(mach_host_self(), HOST_VM_INFO64,
            (host_info64_t)&vm, &count);
        printf("SMP-MEM elapsed=%d vm_status=%d free_pages=%u inactive_pages=%u active_pages=%u compressed_pages=%u\n",
            elapsed, kr, vm.free_count, vm.inactive_count, vm.active_count, vm.compressor_page_count);
        int pids[8192];
        int bytes = proc_listpids(PROC_ALL_PIDS, 0, pids, sizeof(pids));
        for (int i = 0; i < bytes / (int)sizeof(pids[0]); ++i) {
            char name[256] = {0};
            if (proc_name(pids[i], name, sizeof(name)) <= 0) continue;
            if (strcmp(name, "WindowServer") && strcmp(name, "CotEditor")) continue;
            struct rusage_info_v2 usage;
            memset(&usage, 0, sizeof(usage));
            int status = proc_pid_rusage(pids[i], RUSAGE_INFO_V2, (rusage_info_t *)&usage);
            printf("SMP-PROC elapsed=%d pid=%d name=%s status=%d footprint_bytes=%llu resident_bytes=%llu wired_bytes=%llu\n",
                elapsed, pids[i], name, status, (unsigned long long)usage.ri_phys_footprint,
                (unsigned long long)usage.ri_resident_size, (unsigned long long)usage.ri_wired_size);
        }
        fflush(stdout);
        if (elapsed + 5 <= seconds) sleep(5);
    }
    return 0;
}
