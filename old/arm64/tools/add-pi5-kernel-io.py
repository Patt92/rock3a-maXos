from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');x=r/'src/ravynos/Kernel/xnu'
def update(rel,fn,slug):
 p=x/rel;old=r/'arm64/build/source-before'/slug;assert not old.exists();shutil.copy2(p,old);p.write_text(fn(p.read_text()));d=subprocess.run(['diff','-u',str(old),str(p)],capture_output=True,text=True);(r/'arm64/docs'/(slug+'.patch')).write_text(d.stdout)
# Keep PL011 distinct from the Pi3 mini-UART; registers follow ARM PL011.
serial=r'''
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
static vm_offset_t ravyn_pl011_base;
#define RPI5_UART_REG(off) (*(volatile uint32_t *)(ravyn_pl011_base + (off)))
static void ravyn_pl011_init(void)
{
    /* Boot firmware/loader supplies the baud divisor. Preserve it. */
    RPI5_UART_REG(0x38) = 0; /* polling: mask UART interrupts */
    RPI5_UART_REG(0x44) = 0x7ff;
    RPI5_UART_REG(0x2c) = 0x70; /* 8 bits, FIFO */
    RPI5_UART_REG(0x30) = 0x301; /* UART, TX and RX enabled */
}
static int ravyn_pl011_tr0(void) { return !(RPI5_UART_REG(0x18) & (1u << 5)); }
static void ravyn_pl011_td0(int c) { RPI5_UART_REG(0) = (uint32_t)c & 0xff; }
static int ravyn_pl011_rr0(void) { return !(RPI5_UART_REG(0x18) & (1u << 4)); }
static int ravyn_pl011_rd0(void) { return RPI5_UART_REG(0) & 0xff; }
SECURITY_READ_ONLY_LATE(static struct pe_serial_functions) ravyn_pl011_functions = {
    .uart_init = ravyn_pl011_init, .tr0 = ravyn_pl011_tr0,
    .td0 = ravyn_pl011_td0, .rr0 = ravyn_pl011_rr0, .rd0 = ravyn_pl011_rd0
};
#endif

'''
def ser(s):
 n='static void\nregister_serial_functions';assert s.count(n)==1;s=s.replace(n,serial+n)
 n='#ifdef PI3_UART\n\tif (DTFindEntry';assert s.count(n)==1
 insert='''#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
    if (DTFindEntry("compatible", "arm,pl011", &entryP) == kSuccess) {
        if (DTGetProperty(entryP, "reg", (void **)&reg_prop, &prop_size) != kSuccess ||
            prop_size != 2 * sizeof(uintptr_t) || reg_prop[1] < 0x1000) {
            panic("Ravyn PL011: invalid device-tree register tuple");
        }
        ravyn_pl011_base = ml_io_map(soc_base + reg_prop[0], reg_prop[1]);
        if (!ravyn_pl011_base) panic("Ravyn PL011: unable to map UART");
        register_serial_functions(&ravyn_pl011_functions);
    }
#endif
'''
 return s.replace(n,insert+n).replace('i = BCM2837_FSEL_REG(14);','i = BCM2837_GET32(BCM2837_FSEL_REG(14));')
update('pexpert/arm/pe_serial.c',ser,'pi5-pl011-serial.c')
gic=r'''
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
#include <arm/cpu_data_internal.h>
extern void rtclock_intr(unsigned int);
static vm_offset_t ravyn_gic_dist, ravyn_gic_cpu;
volatile uint64_t ravyn_gic_timer_irqs;
#define RPI5_GICD(off) (*(volatile uint32_t *)(ravyn_gic_dist + (off)))
#define RPI5_GICC(off) (*(volatile uint32_t *)(ravyn_gic_cpu + (off)))
static void ravyn_gic_irq(void *target, void *refcon, void *nub, int source)
{
    (void)target; (void)refcon; (void)nub; (void)source;
    uint32_t ack = RPI5_GICC(0x0c), irq = ack & 0x3ff;
    if (irq >= 1020) return;
    if (irq == 30) { /* ARM non-secure physical timer PPI */
        getCpuDatap()->cpu_decrementer = -1;
        ravyn_gic_timer_irqs++;
        rtclock_intr(TRUE);
    } else {
        /* No peripheral driver has enabled another source at this stage. */
        RPI5_GICD(0x180 + 4 * (irq / 32)) = 1u << (irq % 32);
        __asm__ volatile("dsb sy" ::: "memory");
        RPI5_GICC(0x10) = ack;
        panic("Ravyn GICv2: unexpected enabled IRQ %u", irq);
    }
    __asm__ volatile("dsb sy" ::: "memory");
    RPI5_GICC(0x10) = ack;
    __asm__ volatile("isb" ::: "memory");
}
static uint32_t ravyn_pi5_init_gic(void *args)
{
    DTEntry entry; uintptr_t *reg; unsigned int size;
    if (!ravyn_gic_dist) {
        if (DTFindEntry("compatible", "arm,gic-400", &entry) != kSuccess ||
            DTGetProperty(entry, "reg", (void **)&reg, &size) != kSuccess ||
            size < 4 * sizeof(uintptr_t) || reg[1] < 0x1000 || reg[3] < 0x2000)
            panic("Ravyn GICv2: missing distributor/CPU register tuples");
        vm_offset_t soc = pe_arm_get_soc_base_phys();
        ravyn_gic_dist = ml_io_map(soc + reg[0], reg[1]);
        ravyn_gic_cpu = ml_io_map(soc + reg[2], reg[3]);
        if (!ravyn_gic_dist || !ravyn_gic_cpu) panic("Ravyn GICv2: mapping failed");
        RPI5_GICD(0) = 0;
        uint32_t lines = 32 * ((RPI5_GICD(4) & 31) + 1);
        if (lines > 1020) lines = 1020;
        for (uint32_t i = 0; i < (lines + 31) / 32; ++i) {
            RPI5_GICD(0x180 + 4*i) = 0xffffffff; /* disable */
            RPI5_GICD(0x280 + 4*i) = 0xffffffff; /* clear pending */
        }
        for (uint32_t i = 0; i < lines; i += 4)
            RPI5_GICD(0x400 + i) = 0xa0a0a0a0;
        /* Leave every peripheral disabled until a real driver owns it. */
        __asm__ volatile("dsb sy" ::: "memory");
        RPI5_GICD(0) = 1;
        kprintf("Ravyn GICv2: mapped distributor/CPU interface, %u lines\n", lines);
    }
    if (args) {
        RPI5_GICC(0) = 0;
        RPI5_GICC(4) = 0xff;
        RPI5_GICC(8) = 0;
        RPI5_GICD(0x100) = 1u << 30;
        RPI5_GICC(0) = 1;
        ml_install_interrupt_handler(NULL, 0, NULL, ravyn_gic_irq, NULL);
        __asm__ volatile("dsb sy; isb" ::: "memory");
        kprintf("Ravyn GICv2: physical timer PPI30 enabled\n");
    }
    return 1;
}
#endif

'''
def intr(s):
 n='uint32_t\npe_arm_init_interrupts(void *args)';assert s.count(n)==1;s=s.replace(n,gic+n)
 n='\tkprintf("pe_arm_init_interrupts: args: %p\\n", args);';assert s.count(n)==1
 return s.replace(n,n+'''
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
    if (!strcmp(gPESoCDeviceType, "ravyn,pi5-core-io"))
        return ravyn_pi5_init_gic(args);
#endif
''')
update('pexpert/arm/pe_identify_machine.c',intr,'pi5-gic-early.c')
def match(s):
 n="'IONameMatch'     = bcm2837;";assert s.count(n)==1
 return s.replace(n,"'IONameMatch'     = (bcm2837, 'ravyn,pi5-core');")
update('iokit/KernelConfigTables.cpp',match,'pi5-platform-match.cpp')
print('Added PL011 and GICv2 timer support; must build and validate')