/* vma2_el2.c — 4-Core SMP EL2 Micro-Hypervisor for macOS 27.2.1 (26B131) vma2 on Cortex-A76
 *
 * Design invariants:
 *   - HCR_EL2.VM = 0 ALWAYS (zero Stage-2 overhead; native EL1 16 KiB hardware MMU).
 *   - On BCM2712 (TARGET_PI5), GIC-400 occasionally stops asserting physical nIRQ after early
 *     boot even while PPI 27 (ARM Virtual Timer) or an SGI is pending in GICC_HPPIR.
 *     We trap EL1 WFI (HCR_EL2.TWI; WFE is not trapped) per-CPU and, when EL1 IRQs are unmasked and
 *     ISR_EL1.I == 0 with a real pending PPI 27 or SGI in GIC-400, pulse HCR_EL2.IMO|VI
 *     so EL1 enters its native sleh_irq handler. EL1 clears IMO|VI via HVC 0x77770007 on
 *     sleh_irq entry (or EL2 clears it immediately if a physical IRQ arrives first).
 */
#include <stdint.h>

#if defined(TARGET_PI5) && defined(TARGET_ROCK3A)
#error "TARGET_PI5 and TARGET_ROCK3A are mutually exclusive"
#endif

#ifdef TARGET_PI5
#ifndef MALUM_UART_BASE
#define MALUM_UART_BASE 0x1c00030000ULL /* RP1 UART0; malum_pack.py --console */
#endif
#define UART_BASE MALUM_UART_BASE
#define GICD_BASE 0x107fff9000ULL
#define GICC_BASE 0x107fffa000ULL
#elif defined(TARGET_ROCK3A)
/* RK3568 UART2 (snps,dw-apb-uart, reg-shift 2), already programmed by U-Boot. */
#define UART_BASE 0xfe660000ULL
#else
#define UART_BASE 0x09000000ULL
#endif

/* Real boards share the Malum memory layout (cache handoff to secondaries) and the
 * 24 MHz counter contract with the packed Apple DeviceTree. */
#if defined(TARGET_PI5) || defined(TARGET_ROCK3A)
#define MALUM_BOARD 1
#endif

/* Cortex-A76 (BCM2712) and Cortex-A55 (RK3568) number cores in MPIDR.Aff1. On the Pi the
 * GICv2 path keeps XNU's CPU ids at 0..3 (VMPIDR Aff0). GICv3 routes SGIs and finds
 * redistributors by affinity, so the RK3568 build exposes the real Aff1 core number
 * (VMPIDR = cpu << 8) and the Apple DeviceTree cpuN/reg is patched to match. */
#ifdef TARGET_ROCK3A
#include "rock3a_cpu.h"
#define VMPIDR_CPU_SHIFT ROCK3A_AFF_SHIFT
#else
#define VMPIDR_CPU_SHIFT 0
#endif

/* Kernel addresses differ per macOS build: malum_pack.py passes them from kernel_builds.py. */
#if !defined(MALUM_KERNEL_ENTRY_VA) || !defined(MALUM_RESET_DATA_VA) || !defined(MALUM_BOOT_ARGS_KVA) || \
    !defined(MALUM_BOOT_PT_VA) || !defined(MALUM_CPU_TTEP_VA)
#error "build the EL2 stub with malum_pack.py: the kernel addresses come from kernel_builds.py"
#endif
#ifdef TARGET_ROCK3A
#define KC_PHYS_BASE ((uint64_t)ROCK3A_KC_PA) /* board_rock3a.py KC_PA, via rock3a_layout.h */
#define BOOT_ARGS_PA ((uint64_t)ROCK3A_BOOT_ARGS_PA)
#define RAMDISK_PA ((uint64_t)ROCK3A_RAMDISK_PA)
#else
#define KC_PHYS_BASE 0x43004000ULL /* malum_pack.py KC_PA, loaded at VIRT_BASE 0xfffffe0007004000 */
#define BOOT_ARGS_PA    0x48280000ULL
#define RAMDISK_PA 0x48400000ULL       /* malum_pack.py RD_PA */
#endif
#define KVA_TO_PA(va) (KC_PHYS_BASE + ((va) - 0xfffffe0007004000ULL))
#define KERNEL_ENTRY_PA KVA_TO_PA(MALUM_KERNEL_ENTRY_VA)
#define RAMDISK_STAGE_PA 0x08000000ULL /* malum_pack.py INITRD_STAGE_PA */
#define MAX_CPUS        4
#ifdef TARGET_ROCK3A
_Static_assert(MAX_CPUS == ROCK3A_CORES, "EL2 CPU count does not match stack layout");
#endif

#define HCR_IMO   (1ULL << 4)
#define HCR_VI    (1ULL << 7)
#define HCR_TWI   (1ULL << 13)
#define HCR_TWE   (1ULL << 14)
#define HCR_TSC   (1ULL << 19)
#define HCR_TIDCP (1ULL << 20)
#define HCR_RW    (1ULL << 31)

#define RAVYN_HVC_EL0_UNHANDLED   0x77770001ULL
#define RAVYN_HVC_EL0_TIER1       0x77770002ULL
#define RAVYN_HVC_BREADCRUMB      0x77770003ULL
#define RAVYN_HVC_TIMER_RELAY_ACK 0x77770007ULL

static volatile uint64_t g_cpu_entry[MAX_CPUS];
static volatile uint64_t g_cpu_ctx[MAX_CPUS];
static volatile uint64_t g_relay_hcr[MAX_CPUS];
static volatile uint32_t g_relay_active[MAX_CPUS];
static volatile uint64_t g_relay_pulses[MAX_CPUS];

#ifdef TARGET_ROCK3A
/* 16550 layout, 32-bit registers: THR +0x00, LSR +0x14 (THRE bit 5, TEMT bit 6). */
static inline void uart_putc(char c) {
    volatile uint32_t *thr = (volatile uint32_t *)(UART_BASE + 0x00);
    volatile uint32_t *lsr = (volatile uint32_t *)(UART_BASE + 0x14);
    for (unsigned i = 0; (*lsr & (1u << 5)) == 0u; ++i) {
        if (i == 10000u) return;
    }
    *thr = (uint32_t)(unsigned char)c;
}
#else
static inline void uart_putc(char c) {
    volatile uint32_t *dr = (volatile uint32_t *)(UART_BASE + 0x00);
    volatile uint32_t *fr = (volatile uint32_t *)(UART_BASE + 0x18);
    while (*fr & (1u << 5)) {}
    *dr = (uint32_t)(unsigned char)c;
}
#endif

#ifdef TARGET_ROCK3A
#include "rock3a_mlog.h"
#include "rock3a_scmi.h"

/* RAM boot log (rock3a_mlog.h). The real MPIDR picks the ring, so this also works before
 * el2_setup_cpu() has written VMPIDR_EL2. */
static inline volatile uint8_t *mlog_cpu_hdr(void) {
    uint64_t mpidr = 0;
    __asm__ volatile("mrs %0, mpidr_el1" : "=r"(mpidr));
    uint64_t cpu = (mpidr >> ROCK3A_AFF_SHIFT) & 0xffULL;
    if (cpu >= MLOG_CPUS) cpu = 0;
    return (volatile uint8_t *)(MLOG_PA + MLOG_CPU_OFF + cpu * MLOG_CPU_STRIDE);
}

static inline void mlog_clean(volatile const void *p) {
    __asm__ volatile("dc civac, %0" ::"r"(p) : "memory");
}

static void mlog_raw(volatile uint8_t *hdr, char c) {
    const uint64_t cpu = (uint64_t)(hdr - (volatile uint8_t *)(MLOG_PA + MLOG_CPU_OFF)) / MLOG_CPU_STRIDE;
    volatile uint32_t *total = (volatile uint32_t *)hdr;
    const uint32_t t = *total;
    volatile uint8_t *dst = (volatile uint8_t *)(MLOG_PA + MLOG_RING_OFF + cpu * MLOG_RING_SIZE +
                                                 (t & (MLOG_RING_SIZE - 1u)));
    *dst = (uint8_t)c;
    *total = t + 1u;
    mlog_clean(dst);
    mlog_clean(total);
}

/* Fixed-width decimal without a stack buffer (no stack protector in this freestanding stub). */
static void mlog_raw_dec(volatile uint8_t *hdr, uint64_t v, int digits) {
    uint64_t div = 1;
    for (int i = 1; i < digits; ++i) div *= 10ULL;
    for (; div; div /= 10ULL) mlog_raw(hdr, (char)('0' + (v / div) % 10ULL));
}

/* Lines start with "[seconds.microseconds cN] " from the 24 MHz system counter. */
static void mlog_putc(char c) {
    if (c == '\r') return;
    volatile uint8_t *hdr = mlog_cpu_hdr();
    volatile uint32_t *midline = (volatile uint32_t *)(hdr + 0x20);
    if (*midline == 0u) {
        uint64_t now = 0;
        __asm__ volatile("isb\nmrs %0, cntpct_el0" : "=r"(now));
        const uint64_t cpu = (uint64_t)(hdr - (volatile uint8_t *)(MLOG_PA + MLOG_CPU_OFF)) / MLOG_CPU_STRIDE;
        mlog_raw(hdr, '[');
        mlog_raw_dec(hdr, now / 24000000ULL, 5);
        mlog_raw(hdr, '.');
        mlog_raw_dec(hdr, (now % 24000000ULL) / 24ULL, 6);
        mlog_raw(hdr, ' ');
        mlog_raw(hdr, 'c');
        mlog_raw(hdr, (char)('0' + cpu));
        mlog_raw(hdr, ']');
        mlog_raw(hdr, ' ');
    }
    mlog_raw(hdr, c);
    *midline = (c == '\n') ? 0u : 1u;
    mlog_clean(midline);
}

/* Last EL2 entry per CPU: shows how long EL1 kept trapping and from where. */
static void mlog_trap(uint64_t esr, uint64_t elr, uint64_t far) {
    volatile uint8_t *hdr = mlog_cpu_hdr();
    uint64_t now = 0;
    __asm__ volatile("isb\nmrs %0, cntpct_el0" : "=r"(now));
    *(volatile uint32_t *)(hdr + 0x04) += 1u;
    *(volatile uint64_t *)(hdr + 0x08) = now;
    *(volatile uint64_t *)(hdr + 0x10) = esr;
    *(volatile uint64_t *)(hdr + 0x18) = elr;
    *(volatile uint64_t *)(hdr + 0x28) = far;
    mlog_clean(hdr);
    mlog_clean(hdr + 0x28);
    __asm__ volatile("dsb sy" ::: "memory");
}

static inline void el2_putc(char c) {
    mlog_putc(c);
    uart_putc(c);
}
#else
static inline void el2_putc(char c) { uart_putc(c); }
#endif

static void uart_puts(const char *s) {
    while (*s) {
        if (*s == '\n') uart_putc('\r');
        el2_putc(*s++);
    }
}

static void uart_flush(void) {
#ifdef TARGET_ROCK3A
    volatile uint32_t *lsr = (volatile uint32_t *)(UART_BASE + 0x14);
    for (uint32_t i = 0; i < 1000000u && (*lsr & (1u << 6)) == 0u; ++i) {
        __asm__ volatile("yield");
    }
#else
    volatile uint32_t *fr = (volatile uint32_t *)(UART_BASE + 0x18);
    for (uint32_t i = 0; i < 1000000u && (*fr & (1u << 3)); ++i) {
        __asm__ volatile("yield");
    }
#endif
}

static void uart_hex(uint64_t v) {
    static const char h[] = "0123456789abcdef";
    uart_puts("0x");
    for (int i = 60; i >= 0; i -= 4) el2_putc(h[(v >> i) & 0xf]);
}

typedef struct {
    uint64_t x[31];
    uint64_t elr;
    uint64_t spsr;
} TrapFrame;

static uint32_t g_sysreg_logs = 0;
static uint32_t g_hvc_logs = 0;
static uint32_t g_t1_logs = 0;
static uint32_t g_unhandled_el0_logs = 0;

static inline uint64_t el2_current_cpu(void) {
    uint64_t vmpidr = 0;
    __asm__ volatile("mrs %0, vmpidr_el2" : "=r"(vmpidr));
    uint64_t cpu = (vmpidr >> VMPIDR_CPU_SHIFT) & 0xffULL;
    return (cpu < MAX_CPUS) ? cpu : 0ULL;
}

static inline void el2_relay_clear(uint64_t cpu) {
    if (g_relay_active[cpu]) {
        g_relay_active[cpu] = 0u;
        __asm__ volatile("msr hcr_el2, %0\nisb" :: "r"(g_relay_hcr[cpu]) : "memory");
    }
}

#ifdef MALUM_BOARD
static inline uint64_t read_cntfrq(void) {
    uint64_t v = 0;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(v));
    return v;
}
#endif

#ifdef TARGET_PI5
static inline uint64_t read_cntpct(void) {
    uint64_t v = 0;
    __asm__ volatile("isb\nmrs %0, cntpct_el0" : "=r"(v));
    return v;
}

static inline uint64_t read_cntv_ctl(void) {
    uint64_t v = 0;
    __asm__ volatile("mrs %0, cntv_ctl_el0" : "=r"(v));
    return v;
}

static inline uint64_t read_isr_el1(void) {
    uint64_t v = 0;
    __asm__ volatile("mrs %0, isr_el1" : "=r"(v));
    return v;
}

#define RAVYN_HVC_SPI_RELAY_SET 0x77770008ULL
#define SPI_RELAY_WORDS 16u
static volatile uint32_t g_spi_relay_mask[SPI_RELAY_WORDS];

/* Returns 1 when GIC-400 has a genuine pending PPI 27 (vtimer), SGI (0..15),
 * or registered SPI (e.g. RP1 MIP0 MSI-X) on this core while physical nIRQ
 * (ISR_EL1.I) is not being asserted. */
static inline int el2_gic_needs_relay(void) {
    if ((read_isr_el1() & 0x80ULL) != 0ULL) {
        return 0;
    }
    volatile uint32_t *gicc = (volatile uint32_t *)GICC_BASE;
    uint32_t hppir = gicc[0x018 / 4] & 0x3ffu;
    if (hppir == 27u) {
        return ((read_cntv_ctl() & 7ULL) == 5ULL) ? 1 : 0;
    }
    if (hppir < 16u) {
        return 1;
    }
    if (hppir >= 32u && hppir < (SPI_RELAY_WORDS * 32u)) {
        if ((g_spi_relay_mask[hppir >> 5] & (1u << (hppir & 31u))) != 0u) {
            return 1;
        }
    }
    return 0;
}

static volatile uint64_t g_wfx_traps[MAX_CPUS];

static void el2_handle_wfx(TrapFrame *tf, uint32_t iss) {
    tf->elr += 4;
    uint64_t cpu = el2_current_cpu();
    g_wfx_traps[cpu]++;
    if (g_relay_active[cpu]) {
        return;
    }

    const int is_wfe = ((iss & 1u) != 0u);
    if (is_wfe) {
        /* Never stall WFE (EL0 locks or EL1 spinlocks with DAIF.I=1) in EL2, and never
         * inject IMO|VI on an IRQ-masked WFE spinlock. */
        return;
    }
    uint64_t freq = read_cntfrq();
    uint64_t start = read_cntpct();
    /* Cap WFI (machine_idle) poll window to 2 ms; return immediately on real or relayed IRQ. */
    uint64_t limit = freq / 500ULL;

    do {
        if ((read_isr_el1() & 0x80ULL) != 0ULL) {
            return; /* Real physical IRQ arrived; let EL1 take it natively. */
        }
        if (el2_gic_needs_relay()) {
            g_relay_active[cpu] = 1u;
            g_relay_pulses[cpu]++;
            __asm__ volatile("msr hcr_el2, %0\nisb"
                             :: "r"(g_relay_hcr[cpu] | HCR_IMO | HCR_VI) : "memory");
            return;
        }
        __asm__ volatile("yield");
    } while ((read_cntpct() - start) < limit);
}
#endif /* TARGET_PI5 */

static void el2_setup_cpu(uint64_t cpu_id) {
    uint64_t midr = 0;
    __asm__ volatile("mrs %0, midr_el1" : "=r"(midr));
    uint64_t hcr = HCR_RW | HCR_TIDCP | HCR_TSC;
#ifdef MALUM_BOARD
    /* Each PSCI CPU_ON must inherit the same counter rate as the packed Apple DeviceTree.
     * Pi 5: malum-24mhz.bin; RK3568: the SoC's fixed 24 MHz xin24m reference. */
    uint64_t hz = read_cntfrq();
    if (hz != 24000000ULL) {
#ifdef TARGET_PI5
        uart_puts("[EL2] Expected 24 MHz from malum-24mhz.bin, CPU=");
#else
        uart_puts("[EL2] Expected the RK3568 24 MHz system counter, CPU=");
#endif
        uart_hex(cpu_id);
        uart_puts(" CNTFRQ=");
        uart_hex(hz);
        uart_puts("\n");
        for (;;)
            __asm__ volatile("wfe");
    }
#endif
#ifdef TARGET_PI5
    /* Trap WFI (machine_idle) only; do NOT trap WFE (HCR_TWE).
     * XNU machine_idle() executes WFI, while WFE is used by EL1 spinlocks (with DAIF.I=1)
     * and EL0 os_unfair_lock/pthread_mutex. Trapping WFE caused a 5 us stall on every
     * contended kernel spinlock and trapped every userland WFE into EL2. */
    hcr |= HCR_TWI; /* HCR_EL2.VM remains 0 ALWAYS */
#endif
    if (cpu_id < MAX_CPUS) {
        g_relay_hcr[cpu_id] = hcr;
        g_relay_active[cpu_id] = 0u;
    }
    __asm__ volatile("msr hcr_el2, %0" :: "r"(hcr));
#ifdef TARGET_ROCK3A
    __asm__ volatile("isb" ::: "memory");
#endif
    __asm__ volatile("msr cnthctl_el2, %0" :: "r"(3ULL));
    __asm__ volatile("msr cntvoff_el2, %0" :: "r"(0ULL));
    __asm__ volatile("msr cptr_el2, %0" :: "r"(0x33ffULL));
    __asm__ volatile("msr vpidr_el2, %0" :: "r"(midr));
    __asm__ volatile("msr vmpidr_el2, %0" ::"r"(0x80000000ULL | (cpu_id << VMPIDR_CPU_SHIFT)));
#ifdef TARGET_PI5
    /* Enable this core's banked GIC-400 PPI 27 (virtual timer), SGIs 0..15 and CPU interface. */
    volatile uint32_t *gicd = (volatile uint32_t *)GICD_BASE;
    volatile uint32_t *gicc = (volatile uint32_t *)GICC_BASE;
    gicd[0x080 / 4] = 0xffffffffu;   /* GICD_IGROUPR0 = Group 1 (NS) */
    for (uint32_t i = 0; i < 8u; ++i) gicd[(0x400 / 4) + i] = 0u;
    gicd[0x100 / 4] = 0x0800ffffu;   /* GICD_ISENABLER0 = SGIs 0..15 + PPI 27 */
    gicc[0x008 / 4] = 3u;            /* GICC_BPR */
    gicc[0x004 / 4] = 0xffu;         /* GICC_PMR */
    gicc[0x000 / 4] = 7u;            /* GICC_CTLR = EnableGrp0 | EnableGrp1 (FIQEn=0) */
    __asm__ volatile("dsb sy\nisb" ::: "memory");
#endif
    uint64_t pfr0 = 0;
    __asm__ volatile("mrs %0, id_aa64pfr0_el1" : "=r"(pfr0));
    if (((pfr0 >> 24) & 0xfULL) != 0ULL) {
        /* GICv3 system register interface present */
        __asm__ volatile("msr S3_4_C12_C9_5, %0" :: "r"(0xfULL)); /* ICC_SRE_EL2 */
#ifdef TARGET_ROCK3A
        /* Synchronize SRE before any other GIC system register access. */
        __asm__ volatile("isb" ::: "memory");
#endif
        __asm__ volatile("msr S3_4_C12_C11_0, %0" :: "r"(0ULL));  /* ICH_HCR_EL2 */
    }
    __asm__ volatile("msr sctlr_el1, %0" :: "r"(0x30d00800ULL));
    __asm__ volatile("msr cpacr_el1, %0" :: "r"(3ULL << 20));
    __asm__ volatile("isb");
}

#ifdef MALUM_BOARD
/* Clean physical address range [pa, pa+len) from CPU0's PIPT L1/L2/L3 caches to PoC
 * so secondary Cortex-A76/A55 cores starting with SCTLR_EL1.M=0 (non-cacheable) see
 * CPU0's ResetHandlerData, CpuDataEntries, cpu_data_t, const_boot_args, and cpu_ttep! */
static void el2_clean_poc_range(uint64_t pa, uint64_t len) {
    uint64_t p = pa & ~63ULL;
    uint64_t end = pa + len;
    while (p < end) {
        __asm__ volatile("dc civac, %0" :: "r"(p) : "memory");
        p += 64ULL;
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

static void el2_flush_xnu_smp_handoff(void) {
    const uint64_t reset_data_pa = KVA_TO_PA(MALUM_RESET_DATA_VA);
    const uint64_t boot_args_pa  = KVA_TO_PA(MALUM_BOOT_ARGS_KVA);
    const uint64_t boot_pt_pa    = KVA_TO_PA(MALUM_BOOT_PT_VA);
    const uint64_t cpu_ttep_pa   = KVA_TO_PA(MALUM_CPU_TTEP_VA);

    el2_clean_poc_range(reset_data_pa, 0x100ULL);
    el2_clean_poc_range(boot_args_pa,  0x1000ULL);
    el2_clean_poc_range(boot_pt_pa,    0x20000ULL);
    el2_clean_poc_range(cpu_ttep_pa,   0x100ULL);

    uint64_t entries_pa = *(volatile uint64_t *)(reset_data_pa + 8ULL);
#ifdef TARGET_ROCK3A
    if (rock3a_handoff_range(entries_pa, 0x200ULL)) {
#else
    if (entries_pa >= 0x40000000ULL && entries_pa < 0x200000000ULL) {
#endif
        el2_clean_poc_range(entries_pa, 0x200ULL);
        for (uint32_t i = 0; i < 32u; ++i) {
            uint64_t cd_pa = *(volatile uint64_t *)(entries_pa + (uint64_t)i * 16ULL);
#ifdef TARGET_ROCK3A
            if (rock3a_handoff_range(cd_pa, 0x1000ULL)) {
#else
            if (cd_pa >= 0x40000000ULL && cd_pa < 0x200000000ULL) {
#endif
                el2_clean_poc_range(cd_pa, 0x1000ULL);
            }
        }
    }
}
#endif

extern void el2_secondary_trampoline(void);

static inline uint64_t psci_smc4(uint64_t a0, uint64_t a1, uint64_t a2, uint64_t a3) {
    register uint64_t x0 __asm__("x0") = a0;
    register uint64_t x1 __asm__("x1") = a1;
    register uint64_t x2 __asm__("x2") = a2;
    register uint64_t x3 __asm__("x3") = a3;
    __asm__ volatile("smc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3) : "memory");
    return x0;
}

void el2_handle_unhandled(TrapFrame *tf);

#ifdef TARGET_ROCK3A
/* One SCMI clock message on the firmware's channel (rock3a_scmi.h). EL2 runs with its MMU off, so the channel
 * at ROCK3A_SCMI_SHMEM_PA is plain DRAM for both sides. Returns the response status, -101 when busy. */
static int64_t rock3a_scmi_clock(uint32_t message, const uint32_t *payload, unsigned words) {
    volatile uint8_t *shm = (volatile uint8_t *)(uintptr_t)ROCK3A_SCMI_SHMEM_PA;
    static uint32_t token;
    for (uint32_t i = 0; !scmi_free(shm); ++i)
        if (i > 1000000u) return -101;
    scmi_put(shm, scmi_header(SCMI_PROTOCOL_CLOCK, message, token++), payload, words);
    __asm__ volatile("dsb sy" ::: "memory");
    (void)psci_smc4(ROCK3A_SCMI_SMC_ID, 0ULL, 0ULL, 0ULL); /* synchronous: answered on return */
    __asm__ volatile("dsb sy" ::: "memory");
    return scmi_free(shm) ? (int64_t)(int32_t)scmi_get(shm, 0) : -101;
}

/* ROCK3A_HVC_CPU_RATE: set ARMCLK to an allowed rate (set_hz != 0), then read it back into *rate. */
static uint64_t rock3a_cpu_rate(uint64_t set_hz, uint64_t *rate) {
    int64_t status = 0;
    *rate = 0;
    /* static: no stack arrays or address-taken locals, which would need the stack protector's guard symbol */
    static uint32_t payload[4];
    if (set_hz) {
        if (!rock3a_cpu_rate_allowed(set_hz)) return (uint64_t)-100LL;
        scmi_rate_set_payload(set_hz, payload);
        status = rock3a_scmi_clock(SCMI_CLOCK_RATE_SET, payload, 4u);
    }
    payload[0] = SCMI_ARMCLK_ID;
    const int64_t got = rock3a_scmi_clock(SCMI_CLOCK_RATE_GET, payload, 1u);
    if (got == 0) {
        const volatile uint8_t *shm = (const volatile uint8_t *)(uintptr_t)ROCK3A_SCMI_SHMEM_PA;
        *rate = ((uint64_t)scmi_get(shm, 2) << 32) | scmi_get(shm, 1);
    }
    return (uint64_t)(status ? status : got);
}
#endif

void el2_handle_irq(TrapFrame *tf) {
    uint64_t cpu = el2_current_cpu();
    if (g_relay_active[cpu]) {
        /* Physical IRQ arrived during the brief IMO|VI handoff window:
         * drop IMO|VI and return to EL1 so hardware delivers the IRQ natively. */
        el2_relay_clear(cpu);
        return;
    }
    el2_handle_unhandled(tf);
}

void el2_handle_sync(TrapFrame *tf) {
    uint64_t esr = 0, far = 0;
    __asm__ volatile("mrs %0, esr_el2" : "=r"(esr));
    __asm__ volatile("mrs %0, far_el2" : "=r"(far));
    uint32_t ec  = (uint32_t)((esr >> 26) & 0x3f);
    uint32_t iss = (uint32_t)(esr & 0x1ffffff);
#ifdef TARGET_ROCK3A
    mlog_trap(esr, tf->elr, far);
#endif

#ifdef TARGET_PI5
    if (ec == 0x01u) {
        el2_handle_wfx(tf, iss);
        return;
    }
#endif

    if (ec == 0x18u) {
        uint32_t is_read = iss & 1u;
        uint32_t rt      = (iss >> 5) & 31u;
        if (g_sysreg_logs < 24) {
            g_sysreg_logs++;
            uart_puts("[EL2 SYSREG] ");
            uart_puts(is_read ? "MRS " : "MSR ");
            uart_hex(iss); uart_puts(" @ "); uart_hex(tf->elr); uart_puts("\n");
        }
        if (is_read && rt < 31) tf->x[rt] = 0;
        tf->elr += 4;
        return;
    }

    if (ec == 0x16u || ec == 0x17u) {
        uint64_t fid = tf->x[0];
        if (fid == RAVYN_HVC_TIMER_RELAY_ACK) {
            el2_relay_clear(el2_current_cpu());
            tf->x[0] = 0ULL;
        } else if (fid == 0xc4000003ULL) {
            /* PSCI_CPU_ON(target_mpidr, entry_pa, context_id) */
            /* XNU passes the cpuN/reg value from the Apple DeviceTree. */
            uint64_t target = (tf->x[1] >> VMPIDR_CPU_SHIFT) & 0xffULL;
            uint64_t entry  = tf->x[2];
            uint64_t ctx    = tf->x[3];
            uart_puts("[EL2 SMP] PSCI_CPU_ON cpu="); uart_hex(target);
            uart_puts(" entry="); uart_hex(entry);
            uart_puts(" ctx="); uart_hex(ctx); uart_puts("\n");
#ifdef TARGET_ROCK3A
            if (rock3a_secondary_target(tf->x[1]) && entry && !(entry & 3u)) {
#else
            if (target > 0 && target < MAX_CPUS) {
#endif
                g_cpu_ctx[target] = ctx;
                __asm__ volatile("dmb ishst" ::: "memory");
                g_cpu_entry[target] = entry;
                __asm__ volatile("dsb ishst" ::: "memory");
                /* Wake secondary CPU via firmware/QEMU PSCI SMC into our EL2 trampoline */
                __asm__ volatile("dc civac, %0\ndc civac, %1\ndsb sy"
                                 :: "r"(&g_cpu_ctx[target]), "r"(&g_cpu_entry[target]) : "memory");
#ifdef MALUM_BOARD
                el2_flush_xnu_smp_handoff();
                uint64_t psci_mpidr = target << 8; /* A76 (BCM2712) and A55 (RK3568): Aff1 = core */
#else
                uint64_t psci_mpidr = target;
#endif
                uint64_t rc = psci_smc4(0xc4000003ULL, psci_mpidr,
                                        (uint64_t)(uintptr_t)el2_secondary_trampoline, target);
                uart_puts("[EL2 SMP] smc PSCI_CPU_ON rc="); uart_hex(rc); uart_puts("\n");
                __asm__ volatile("sev" ::: "memory");
#ifdef TARGET_ROCK3A
                /* PSCI_ALREADY_ON does not mean that this entry/context ran. */
                tf->x[0] = rc;
#else
                tf->x[0] = (rc == 0 || rc == (uint64_t)-4LL) ? 0ULL : rc;
#endif
            } else {
                tf->x[0] = (uint64_t)-2LL; /* INVALID_PARAMETERS */
            }
        } else if (fid == RAVYN_HVC_BREADCRUMB) {
            uart_puts("[BREADCRUMB] id="); uart_hex(tf->x[1]);
            uart_puts(" a0="); uart_hex(tf->x[2]);
            uart_puts(" a1="); uart_hex(tf->x[3]); uart_puts("\n");
            tf->x[0] = 0ULL;
#ifdef TARGET_ROCK3A
        } else if (fid == MLOG_HVC_TEXT) {
            /* Kext klog() text, 24 bytes per call, as little-endian register bytes. */
            volatile uint8_t *hdr = mlog_cpu_hdr();
            *(volatile uint32_t *)(hdr + 0x24) += 1u;
            for (int r = 1; r <= 3; ++r) {
                uint64_t w = tf->x[r];
                int end = 0;
                for (int b = 0; b < 8; ++b, w >>= 8) {
                    const char c = (char)(w & 0xffULL);
                    if (c == 0) { end = 1; break; }
                    mlog_putc(c);
                }
                if (end) break;
            }
            tf->x[0] = 0ULL;
#endif
#ifdef TARGET_ROCK3A
        } else if (fid == ROCK3A_HVC_CPU_RATE) {
            uint64_t rate = 0;
            tf->x[0] = rock3a_cpu_rate(tf->x[1], &rate);
            tf->x[1] = rate;
#endif
        } else if (fid == RAVYN_HVC_EL0_TIER1) {
            if (g_t1_logs < 12) {
                g_t1_logs++;
                uart_puts("[EL1-(e) TIER1] pc="); uart_hex(tf->x[1]);
                uart_puts(" insn="); uart_hex(tf->x[2]);
                uart_puts(" page_rewrites="); uart_hex(tf->x[3]); uart_puts("\n");
            }
            tf->x[0] = 0ULL;
        } else if (fid == RAVYN_HVC_EL0_UNHANDLED) {
            if (g_unhandled_el0_logs < 24) {
                g_unhandled_el0_logs++;
                uart_puts("[EL1-(e) UNHANDLED EL0] pc="); uart_hex(tf->x[1]);
                uart_puts(" insn="); uart_hex(tf->x[2]);
                uart_puts(" pa="); uart_hex(tf->x[3]); uart_puts("\n");
            }
            tf->x[0] = 0ULL;
        } else if (fid == 0x77770008ULL) {
#ifdef TARGET_PI5
            const uint32_t intid = (uint32_t)tf->x[1];
            const uint32_t en = (uint32_t)tf->x[2];
            if (intid >= 32u && intid < (SPI_RELAY_WORDS * 32u)) {
                const uint32_t w = intid >> 5;
                const uint32_t bit = 1u << (intid & 31u);
                if (en) {
                    g_spi_relay_mask[w] |= bit;
                    /* Route this SPI to all 4 Cortex-A76 cores (GIC-400 1-N model)
                     * so any idle core in WFI/EL2 delivers it immediately. */
                    volatile uint32_t *gicd = (volatile uint32_t *)GICD_BASE;
                    const uint32_t reg = (0x800u / 4u) + (intid >> 2);
                    const uint32_t shift = (intid & 3u) * 8u;
                    uint32_t cur = gicd[reg];
                    cur = (cur & ~(0xffu << shift)) | (0x0fu << shift);
                    gicd[reg] = cur;
                    __asm__ volatile("dsb sy\nisb" ::: "memory");
                } else {
                    g_spi_relay_mask[w] &= ~bit;
                }
                tf->x[0] = 0ULL;
            } else {
                tf->x[0] = (uint64_t)-2LL;
            }
#else
            tf->x[0] = 0ULL;
#endif
        } else if ((fid & 0xffff0000ULL) == 0xc1000000ULL) {
            tf->x[0] = 0ULL;
        } else if (fid == 0x84000008ULL || fid == 0x84000009ULL) {
            /* PSCI SYSTEM_OFF / SYSTEM_RESET: advertised by PSCI_FEATURES below, so they
             * must actually reach firmware. On success neither call returns. */
            uart_puts(fid == 0x84000008ULL ? "[EL2] PSCI SYSTEM_OFF\n" : "[EL2] PSCI SYSTEM_RESET\n");
#ifdef TARGET_ROCK3A
            /* While U-Boot's log stamp is set, power-off would discard the RAM log (and stop the
             * watchdog). A warm reset lets the next boot script save it and then power off. */
            {
                volatile uint32_t *stamp = (volatile uint32_t *)(MLOG_PA + MLOG_UBOOT_STAMP_OFF);
                if (stamp[0] == MLOG_UBOOT_STAMP_LO && stamp[1] == MLOG_UBOOT_STAMP_HI) {
                    if (fid == 0x84000008ULL) {
                        uart_puts("[EL2] log capture armed: SYSTEM_OFF becomes SYSTEM_RESET\n");
                        fid = 0x84000009ULL;
                    }
                    /* A reset drops dirty cache lines, and XNU's message buffer lives in the
                     * kernelcache's cached data. DC CIVAC to PoC reaches every core's caches. */
                    uart_puts("[EL2] cleaning XNU kernel image to DRAM\n");
                    el2_clean_poc_range(MLOG_XNU_CLEAN_PA, BOOT_ARGS_PA + 0x10000ULL - MLOG_XNU_CLEAN_PA);
                }
            }
#endif
            uart_flush();
            uint64_t rc = psci_smc4(fid, 0ULL, 0ULL, 0ULL);
            uart_puts("[EL2] PSCI rc=");
            uart_hex(rc);
            uart_puts("\n");
            uart_flush();
            tf->x[0] = rc;
        } else if (fid == 0x84000000ULL) {
            tf->x[0] = 0x00010001ULL; /* PSCI 1.1 */
        } else if (fid == 0x8400000aULL) {
            tf->x[0] = (tf->x[1] == 0xc4000003ULL || tf->x[1] == 0x84000008ULL ||
                        tf->x[1] == 0x84000009ULL) ? 0ULL : (uint64_t)-1LL;
        } else {
            if (g_hvc_logs < 8) {
                g_hvc_logs++;
                uart_puts("[EL2 HVC/SMC] fid="); uart_hex(fid);
                uart_puts(" @ "); uart_hex(tf->elr); uart_puts("\n");
            }
            tf->x[0] = (uint64_t)-1LL;
        }
        if (ec == 0x17u) tf->elr += 4;
        return;
    }

    uart_puts("\n[EL2 UNEXPECTED SYNC] EC="); uart_hex(ec);
    uart_puts(" ESR="); uart_hex(esr);
    uart_puts(" ELR="); uart_hex(tf->elr);
    uart_puts(" FAR="); uart_hex(far); uart_puts("\n");
    for (;;) __asm__ volatile("wfe");
}

void el2_handle_unhandled(TrapFrame *tf) {
    uint64_t esr = 0, far = 0;
    __asm__ volatile("mrs %0, esr_el2" : "=r"(esr));
    __asm__ volatile("mrs %0, far_el2" : "=r"(far));
    uart_puts("\n[EL2 UNHANDLED] ESR="); uart_hex(esr);
    uart_puts(" ELR="); uart_hex(tf->elr);
    uart_puts(" FAR="); uart_hex(far); uart_puts("\n");
    for (;;) __asm__ volatile("wfe");
}

extern void enter_el1_kernel(uint64_t entry_pa, uint64_t x0_arg);

#ifdef MALUM_EL2_RAMDISK_CHECK
static uint64_t apfs_fletcher64(const volatile uint32_t *blk) {
    uint64_t s1 = 0, s2 = 0;
    for (int i = 2; i < 1024; ++i) {
        s1 = (s1 + blk[i]) % 0xFFFFFFFFULL;
        s2 = (s2 + s1) % 0xFFFFFFFFULL;
    }
    uint64_t c1 = 0xFFFFFFFFULL - ((s1 + s2) % 0xFFFFFFFFULL);
    uint64_t c2 = 0xFFFFFFFFULL - ((s1 + c1) % 0xFFFFFFFFULL);
    return (c2 << 32) | c1;
}

/* Verify the ramdisk's APFS container superblock (Fletcher-64) at the firmware's load address
 * and after stage 1 copied it, and report where the two first differ. */
static void el2_check_ramdisk(void) {
    const volatile uint32_t *src = (const volatile uint32_t *)RAMDISK_STAGE_PA;
    const volatile uint32_t *dst = (const volatile uint32_t *)RAMDISK_PA;
    if (dst[8] != 0x4253584EU) return; /* no "NXSB" at +32: no ramdisk staged */
    uart_puts("[PI5-M27-EL2] Ramdisk NXSB cksum stored=");
    uart_hex(dst[0] | ((uint64_t)dst[1] << 32));
    uart_puts(" staged=");
    uart_hex(apfs_fletcher64(src));
    uart_puts(" copied=");
    uart_hex(apfs_fletcher64(dst));
    uart_puts("\n");
    uint64_t diffs = 0, first = ~0ULL;
    for (uint64_t i = 0; i < 1024; ++i) {
        if (src[i] != dst[i]) {
            if (first == ~0ULL) first = i;
            ++diffs;
        }
    }
    if (first != ~0ULL) {
        uart_puts("[PI5-M27-EL2] Ramdisk copy differs: words=");
        uart_hex(diffs);
        uart_puts(" first@");
        uart_hex(first * 4);
        uart_puts(" staged=");
        uart_hex(src[first]);
        uart_puts(" copied=");
        uart_hex(dst[first]);
        uart_puts("\n");
    }
}
#endif

void el2_secondary_main(uint64_t cpu_id) {
    if (cpu_id >= MAX_CPUS) { for (;;) __asm__ volatile("wfe"); }
    while (g_cpu_entry[cpu_id] == 0) {
        __asm__ volatile("wfe" ::: "memory");
    }
    __asm__ volatile("dmb ish" ::: "memory");
    uint64_t entry = g_cpu_entry[cpu_id];
    uint64_t ctx   = g_cpu_ctx[cpu_id];
    el2_setup_cpu(cpu_id);
    uart_puts("[EL2 SMP] Secondary CPU online -> EL1 cpu="); uart_hex(cpu_id); uart_puts("\n");
    enter_el1_kernel(entry, ctx);
}

void el2_main(void) {
    for (int i = 0; i < MAX_CPUS; ++i) {
        g_cpu_entry[i]    = 0ULL;
        g_cpu_ctx[i]      = 0ULL;
        g_relay_hcr[i]    = 0ULL;
        g_relay_active[i] = 0u;
        g_relay_pulses[i] = 0ULL;
#ifdef TARGET_PI5
        g_wfx_traps[i]    = 0ULL;
#endif
    }
    g_sysreg_logs = 0u;
    g_hvc_logs = 0u;
    g_t1_logs = 0u;
    g_unhandled_el0_logs = 0u;

    uart_puts("\n============================================================\n");
#ifdef TARGET_ROCK3A
#define EL2_TAG "[ROCK3A-M27-EL2] "
    uart_puts(EL2_TAG "RK3568 Cortex-A55 EL2 online\n");
#else
#define EL2_TAG "[PI5-M27-EL2] "
    uart_puts(EL2_TAG "4-Core SMP Cortex-A76 EL2 Micro-Hypervisor Online!\n");
#endif
    uart_puts(EL2_TAG "Target: Apple macOS 27.2.1 (26B131) vma2\n");

    uint64_t midr = 0, mmfr0 = 0, cntfrq = 0;
    __asm__ volatile("mrs %0, midr_el1" : "=r"(midr));
    __asm__ volatile("mrs %0, id_aa64mmfr0_el1" : "=r"(mmfr0));
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(cntfrq));
    uart_puts(EL2_TAG "MIDR="); uart_hex(midr);
    uart_puts(" MMFR0="); uart_hex(mmfr0);
    uart_puts(" CNTFRQ="); uart_hex(cntfrq); uart_puts("\n");

    el2_setup_cpu(0);
#ifdef MALUM_EL2_RAMDISK_CHECK
    el2_check_ramdisk();
#endif

    uart_puts(EL2_TAG "Entering macOS EL1 @ ");
    uart_hex(KERNEL_ENTRY_PA);
    uart_puts(" boot_args="); uart_hex(BOOT_ARGS_PA); uart_puts("\n");
    uart_puts("============================================================\n");

    enter_el1_kernel(KERNEL_ENTRY_PA, BOOT_ARGS_PA);
}
