/*
 * GICv3 with two security states (RK3568 GIC-600 under TF-A BL31, GICD_CTLR.DS = 0).
 * Included by malum_el1_shim.c when built with -DMALUM_GICV3_NS_ONLY (inject_el1_shim.py --board rock3a).
 *
 * The vma2 kernel expects VMApple's single-security-state GIC: pe_fiq_init puts the virtual timer
 * (PPI 27) in Group 0 and takes it as an FIQ via ICC_IAR0_EL1. With DS = 0, Group 0 is Secure:
 * GICR_IGROUPR0 is RAZ/WI to Non-secure writes, so PPI 27 stays Group 1 Non-secure and arrives as
 * an IRQ, and Group 0 CPU-interface registers belong to EL3 (with SCR_EL3.FIQ = 1 Non-secure EL1
 * accesses to them trap to EL3). This mode therefore programs only Group 1 state here, takes
 * PPI 27 from sleh_irq like the Pi 5 GICv2 path does, and never touches a Group 0 register.
 * inject_el1_shim.py also NOPs AppleARMGICv3's ICC_BPR0_EL1 / ICC_IGRPEN0_EL1 writes.
 *
 * Unverified on hardware: whether the vendor BL31 leaves every redistributor awake and Group 1
 * Non-secure enabled in GICD_CTLR before handoff (Linux relies on the same).
 */

#include "rock3a_cpu.h"

#define GICR_FRAME_STRIDE 0x20000u
#define GICR_MAX_FRAMES 4u /* board_rock3a.GICR_SIZE / GICR_FRAME_STRIDE */
#define GICR_TYPER_HI 0x0cu
#define GICR_TYPER_LO 0x08u
#define GICR_TYPER_LAST (1u << 4)
#define GICR_WAKER 0x14u
#define GICR_WAKER_PROCESSOR_SLEEP (1u << 1)
#define GICR_WAKER_CHILDREN_ASLEEP (1u << 2)
#define GICR_SGI_ISENABLER0 (0x10000u + 0x100u)
#define GICR_SGI_ISPENDR0 (0x10000u + 0x200u)
#define GICD_ISPENDR 0x200u
#define GIC_VTIMER_PPI 27u
#define GIC_INTID_MASK 0xffffffULL
#define GIC_FIRST_SPECIAL_INTID 1020u
#define GIC_FIRST_LPI 8192u

static inline uint64_t gicv3_ns_mpidr_aff10(void) {
    uint64_t mpidr = 0;
    __asm__ volatile("mrs %0, mpidr_el1" : "=r"(mpidr));
    return mpidr & 0xffffULL;
}

/* This CPU's redistributor RD_base, found by GICR_TYPER affinity like stock pe_fiq_init.
 * EL2 sets VMPIDR Aff1 = core and the Apple DeviceTree cpuN/reg to match. */
static inline volatile uint8_t *gicv3_ns_this_redist(void) {
    volatile uint8_t *base = *(volatile uint8_t *volatile *)VMA2_GICC_VA_PTR;
    if (!base) return 0;
    const uint64_t aff = gicv3_ns_mpidr_aff10();
    for (uint32_t i = 0; i < GICR_MAX_FRAMES; ++i) {
        volatile uint8_t *rd = base + (uint64_t)i * GICR_FRAME_STRIDE;
        const uint32_t typer_hi = *(volatile uint32_t *)(rd + GICR_TYPER_HI);
        if ((typer_hi & 0xffffu) == aff) return rd;
        if (*(volatile uint32_t *)(rd + GICR_TYPER_LO) & GICR_TYPER_LAST) break;
    }
    return 0;
}

__attribute__((section(".text.gicv2"))) int ravyn_gicv3_ns_pe_fiq_init(void) {
    volatile uint8_t *rd = gicv3_ns_this_redist();
    if (!rd) {
        /* Returning 1 still skips the stock Group 0 setup; without a frame there is no timer. */
        hvc_crumb(0x6500ULL, gicv3_ns_mpidr_aff10(), 0ULL);
        return 1;
    }
    volatile uint32_t *waker = (volatile uint32_t *)(rd + GICR_WAKER);
    if (*waker & (GICR_WAKER_PROCESSOR_SLEEP | GICR_WAKER_CHILDREN_ASLEEP)) {
        /* Normally done by BL31 on CPU_ON; ProcessorSleep may be WI to Non-secure writes. */
        if (*waker & GICR_WAKER_PROCESSOR_SLEEP) *waker &= ~GICR_WAKER_PROCESSOR_SLEEP;
        __asm__ volatile("dsb sy" ::: "memory");
        for (uint32_t i = 0; i < 1000000u && (*waker & GICR_WAKER_CHILDREN_ASLEEP); ++i) {
            __asm__ volatile("yield");
        }
        if (*waker & (GICR_WAKER_PROCESSOR_SLEEP | GICR_WAKER_CHILDREN_ASLEEP)) {
            hvc_crumb(0x6501ULL, gicv3_ns_mpidr_aff10(), *waker);
            return 1; // No SGI/PPI access to a sleeping redistributor.
        }
    }
    *(volatile uint32_t *)(rd + GICR_SGI_ISENABLER0) = 1u << GIC_VTIMER_PPI;
    __asm__ volatile("dsb sy" ::: "memory");

    uint64_t sre = 0;
    __asm__ volatile("mrs %0, S3_0_C12_C12_5" : "=r"(sre)); /* ICC_SRE_EL1 */
    __asm__ volatile("msr S3_0_C12_C12_5, %0\nisb" ::"r"(sre | 1ULL));
    __asm__ volatile("msr S3_0_C12_C12_3, xzr");             /* ICC_BPR1_EL1 = 0 */
    __asm__ volatile("msr S3_0_C4_C6_0, %0" ::"r"(0xffULL)); /* ICC_PMR_EL1 */
    uint64_t ctlr = 0;
    __asm__ volatile("mrs %0, S3_0_C12_C12_4" : "=r"(ctlr));                      /* ICC_CTLR_EL1 */
    __asm__ volatile("msr S3_0_C12_C12_4, %0\nisb" ::"r"(rock3a_icc_ctlr(ctlr))); /* EOImode 0 */
    __asm__ volatile("msr S3_0_C12_C12_7, %0\nisb" ::"r"(1ULL));                  /* ICC_IGRPEN1_EL1 */
    hvc_crumb(0x6510ULL, gicv3_ns_mpidr_aff10(), *(volatile uint32_t *)(rd + GICR_SGI_ISENABLER0));
    return 1;
}

/* Put an interrupt acknowledged here back to pending so AppleARMGICv3 acknowledges it again. */
static inline void gicv3_ns_repend(uint32_t intid) {
    if (intid < 32u) {
        volatile uint8_t *rd = gicv3_ns_this_redist();
        if (rd) {
            *(volatile uint32_t *)(rd + GICR_SGI_ISPENDR0) = 1u << intid;
            __asm__ volatile("dsb sy" ::: "memory");
            return;
        }
    } else if (intid < GIC_FIRST_SPECIAL_INTID) {
        volatile uint32_t *gicd = (volatile uint32_t *)(*(volatile uint64_t *)VMA2_GICD_VA_PTR);
        if (gicd) {
            gicd[(GICD_ISPENDR / 4u) + (intid / 32u)] = 1u << (intid % 32u);
            __asm__ volatile("dsb sy" ::: "memory");
            return;
        }
    }
    hvc_crumb(0x6400ULL, intid, 0ULL); /* LPIs cannot be re-pended; none are configured */
}

/* sleh_irq hook body: returns 0 when handled here, else the interrupt controller to dispatch to. */
static inline __attribute__((always_inline)) uint64_t ravyn_gicv3_ns_sleh_irq(uint64_t ic) {
    uint64_t hppir = 0;
    __asm__ volatile("mrs %0, S3_0_C12_C12_2" : "=r"(hppir)); /* ICC_HPPIR1_EL1, no acknowledge */
    if ((hppir & GIC_INTID_MASK) != GIC_VTIMER_PPI && ic != 0ULL) {
        return ic;
    }
    uint64_t iar = 0;
    __asm__ volatile("mrs %0, S3_0_C12_C12_0" : "=r"(iar)); /* ICC_IAR1_EL1 */
    const uint32_t intid = (uint32_t)(iar & GIC_INTID_MASK);
    if (intid == GIC_VTIMER_PPI) {
        dispatch_vtimer(iar);
    } else if (ic == 0ULL && intid < GIC_FIRST_SPECIAL_INTID) {
        hvc_crumb(0x6200ULL, intid, 0ULL); /* before AppleARMGICv3 attaches: dropped */
    }
    if (intid < GIC_FIRST_SPECIAL_INTID || intid >= GIC_FIRST_LPI) {
        __asm__ volatile("dsb sy\nmsr S3_0_C12_C12_1, %0\nisb" ::"r"(iar) : "memory"); /* ICC_EOIR1_EL1 */
    }
    /* HPPIR1 is only a peek: IAR1 can return a different, newer interrupt. Hand it back. */
    if (intid != GIC_VTIMER_PPI && (intid < GIC_FIRST_SPECIAL_INTID || intid >= GIC_FIRST_LPI) &&
        ic != 0ULL) {
        gicv3_ns_repend(intid);
        return ic;
    }
    return 0ULL;
}
