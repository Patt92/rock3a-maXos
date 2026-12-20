/* Exercise each XNU logical processor and verify the CPU-count ABI. */
#include <mach/mach.h>
#include <mach/processor_info.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/sysctl.h>
#include <time.h>
#include <unistd.h>

#define LIMIT 64
static _Atomic unsigned long seen[LIMIT];
static _Atomic unsigned int invalid;
static _Atomic int start_work, stop_work;
static unsigned int expected;

static unsigned int current_cpu(void)
{
    struct __attribute__((packed)) { uint16_t limit; uint64_t base; } idtr;
    __asm__ volatile("sidt %0" : "=m" (idtr));
    return idtr.limit & 0xfff;
}

static void *worker(void *argument)
{
    uint64_t value = (uintptr_t)argument + 1;
    while (!atomic_load(&start_work)) { }
    while (!atomic_load(&stop_work)) {
        unsigned int cpu = current_cpu();
        if (cpu < expected) atomic_fetch_add(&seen[cpu], 1);
        else atomic_fetch_add(&invalid, 1);
        for (unsigned int i = 0; i < 20000; ++i)
            value = value * UINT64_C(2862933555777941757) + UINT64_C(3037000493);
        __asm__ volatile("" : "+r" (value));
    }
    return NULL;
}

static int count(const char *name)
{
    int value = -1;
    size_t size = sizeof(value);
    if (sysctlbyname(name, &value, &size, NULL, 0)) perror(name);
    return value;
}

static int snapshot(processor_cpu_load_info_t *info, natural_t *cpus,
    mach_msg_type_number_t *length)
{
    kern_return_t result = host_processor_info(mach_host_self(),
        PROCESSOR_CPU_LOAD_INFO, cpus, (processor_info_array_t *)info, length);
    if (result != KERN_SUCCESS) fprintf(stderr, "host_processor_info: %d\n", result);
    return result == KERN_SUCCESS;
}

int main(int argc, char **argv)
{
    expected = argc > 1 ? (unsigned int)strtoul(argv[1], NULL, 10) : 0;
    if (!expected || expected > LIMIT) return 2;
    int ncpu = count("hw.ncpu"), logical = count("hw.logicalcpu_max");
    int active = count("hw.activecpu"), physical = count("hw.physicalcpu_max");
    volatile const uint8_t *commpage = (volatile const uint8_t *)UINT64_C(0x7fffffe00000);
    unsigned int cp_active = commpage[0x34], cp_phys = commpage[0x35];
    unsigned int cp_logical = commpage[0x36];
    printf("SMP-ABI expected=%u ncpu=%d logical_max=%d physical_max=%d active=%d "
        "commpage_logical=%u commpage_physical=%u commpage_active=%u\n",
        expected, ncpu, logical, physical, active, cp_logical, cp_phys, cp_active);
    int pass = ncpu == (int)expected && logical == (int)expected &&
        active == (int)expected && cp_logical == expected && cp_active == expected;
    processor_cpu_load_info_t before = NULL, after = NULL;
    natural_t before_n = 0, after_n = 0;
    mach_msg_type_number_t before_len = 0, after_len = 0;
    if (!snapshot(&before, &before_n, &before_len)) return 1;
    pthread_t threads[LIMIT * 2];
    unsigned int nthreads = 0;
    for (; nthreads < expected * 2; ++nthreads)
        if (pthread_create(&threads[nthreads], NULL, worker, (void *)(uintptr_t)nthreads)) break;
    atomic_store(&start_work, 1);
    sleep(8);
    atomic_store(&stop_work, 1);
    for (unsigned int i = 0; i < nthreads; ++i) pthread_join(threads[i], NULL);
    if (!snapshot(&after, &after_n, &after_len)) return 1;
    pass &= before_n == expected && after_n == expected && nthreads == expected * 2;
    for (unsigned int i = 0; i < expected; ++i) {
        unsigned int user = 0, system = 0;
        if (i < before_n && i < after_n) {
            user = after[i].cpu_ticks[CPU_STATE_USER] - before[i].cpu_ticks[CPU_STATE_USER];
            system = after[i].cpu_ticks[CPU_STATE_SYSTEM] - before[i].cpu_ticks[CPU_STATE_SYSTEM];
        }
        printf("SMP-CPU logical=%u samples=%lu user_ticks_delta=%u system_ticks_delta=%u\n",
            i, atomic_load(&seen[i]), user, system);
        pass &= atomic_load(&seen[i]) > 0 && user > 0;
    }
    pass &= atomic_load(&invalid) == 0;
    printf("SMP-ACCEPTANCE %s invalid_cpu_samples=%u\n", pass ? "PASS" : "FAIL", atomic_load(&invalid));
    vm_deallocate(mach_task_self(), (vm_address_t)before, before_len * sizeof(integer_t));
    vm_deallocate(mach_task_self(), (vm_address_t)after, after_len * sizeof(integer_t));
    return pass ? 0 : 1;
}
