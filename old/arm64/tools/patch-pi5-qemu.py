#!/usr/bin/env python3
"""Add a clearly labelled Pi5 CPU/GIC/UART development model, not RP1/GPU."""
from pathlib import Path
import subprocess
r=Path('/mnt/build/ravynOS/arm64');q=r/'tools/qemu-source';p=q/'hw/arm/virt.c';s=p.read_text();assert 'ravyn-pi5-core' not in s
helper='''/* Pi 5 core development model. Non-Pi virtual peripherals remain labelled
 * as such. No RP1, VideoCore, EEPROM or BCM2712 storage implementation. */
#define TYPE_RAVYN_PI5_CORE MACHINE_TYPE_NAME("ravyn-pi5-core")
static bool ravyn_pi5_core(VirtMachineState *vms)
{
    return !strcmp(object_get_typename(OBJECT(vms)), TYPE_RAVYN_PI5_CORE);
}

'''
s=s.replace('static const MemMapEntry base_memmap[] = {',helper+'static const MemMapEntry base_memmap[] = {')
needle='''    for (i = 0; i < ARRAY_SIZE(base_memmap); i++) {
        vms->memmap[i] = base_memmap[i];
    }
'''
assert s.count(needle)==1
s=s.replace(needle,needle+'''
    if (ravyn_pi5_core(vms)) {
        /* Move virtual-only devices out of low DDR. Core interfaces use the
         * physical addresses in Raspberry Pi's bcm2712.dtsi. */
        for (i = 0; i < ARRAY_SIZE(base_memmap); i++) {
            if (i != VIRT_MEM) vms->memmap[i].base += 0x1000000000ULL;
        }
        vms->memmap[VIRT_MEM].base = 0;
        vms->memmap[VIRT_CPUPERIPHS] = (MemMapEntry){0x107fff9000ULL, 0x7000};
        vms->memmap[VIRT_GIC_DIST] = (MemMapEntry){0x107fff9000ULL, 0x1000};
        vms->memmap[VIRT_GIC_CPU] = (MemMapEntry){0x107fffa000ULL, 0x2000};
        vms->memmap[VIRT_GIC_HYP] = (MemMapEntry){0x107fffc000ULL, 0x2000};
        vms->memmap[VIRT_GIC_VCPU] = (MemMapEntry){0x107fffe000ULL, 0x2000};
        vms->memmap[VIRT_UART0] = (MemMapEntry){0x107d001000ULL, 0x1000};
    }
''')
s=s.replace('''    uint8_t clustersz;

    /*''','''    uint8_t clustersz;

    if (ravyn_pi5_core(vms)) return (uint64_t)idx << 8;

    /*''',1)
needle='qdev_prop_set_uint32(vms->gic, "num-irq", NUM_IRQS + 32);'
s=s.replace(needle,'qdev_prop_set_uint32(vms->gic, "num-irq", ravyn_pi5_core(vms) ? 512 : NUM_IRQS + 32);')
# UART10's SPI is 121, not virt's SPI1. Other virtual-only IRQs retain virt IDs.
s=s.replace('int irq = vms->irqmap[uart];','int irq = (ravyn_pi5_core(vms) && uart == VIRT_UART0) ? 121 : vms->irqmap[uart];')
info='''static const char *ravyn_pi5_default_cpu(const MachineState *ms)
{
    return ARM_CPU_TYPE_NAME("cortex-a76");
}
static void ravyn_pi5_instance_init(Object *obj)
{
    VirtMachineState *vms = VIRT_MACHINE(obj);
    vms->gic_version = VIRT_GIC_VERSION_2;
    vms->virt = true;
    vms->highmem_ecam = false;
    vms->highmem_mmio = false;
    vms->highmem_redists = false;
    vms->msi_controller = VIRT_MSI_CTRL_OFF;
}
static void ravyn_pi5_class_init(ObjectClass *oc, const void *data)
{
    MachineClass *mc = MACHINE_CLASS(oc);
    mc->desc = "Ravyn Pi5 core development (A76/GICv2/UART10; no RP1/GPU)";
    mc->get_default_cpu_type = ravyn_pi5_default_cpu;
    mc->default_ram_size = 8 * GiB;
    mc->max_cpus = 4;
    mc->default_cpus = 4;
}
static const TypeInfo ravyn_pi5_info = {
    .name = TYPE_RAVYN_PI5_CORE,
    .parent = TYPE_VIRT_MACHINE,
    .class_init = ravyn_pi5_class_init,
    .instance_init = ravyn_pi5_instance_init,
};

'''
s=s.replace('static void machvirt_machine_init(void)',info+'static void machvirt_machine_init(void)')
s=s.replace('type_register_static(&virt_machine_info);','type_register_static(&virt_machine_info);\n    type_register_static(&ravyn_pi5_info);')
p.write_text(s)
patch=subprocess.check_output(['git','-C',str(q),'diff','--','hw/arm/virt.c'],text=True);(r/'docs/qemu-pi5-core.patch').write_text(patch)
print('QEMU source',subprocess.check_output(['git','-C',str(q),'rev-parse','HEAD'],text=True).strip());print('Patch saved; no runtime acceptance yet')