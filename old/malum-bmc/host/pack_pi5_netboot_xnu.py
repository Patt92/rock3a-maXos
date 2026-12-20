#!/usr/bin/env python3
"""Package a prepared XNU ARM64 kernel + Apple DT + boot_args into a real
Raspberry Pi 5 (BCM2712) netbootable kernel_2712.img (+ optional ramdisk.img).

Features:
  - Relocates XNU physical aperture to physBase = 0x40000000 (1 GiB),
    memSize = 0x1c0000000 (7 GiB contiguous clean upper RAM on Pi 5 8 GB),
    avoiding atf@0 (0x0..0x80000) and VideoCore (0x28000000..0x3fffffff).
  - Maps Apple DT arm-io ranges to 0x10_0000_0000 (size 0x10_0000_0000) and
    uart10 reg offset to 0x0c_0003_0000 -> physical 0x1c_0003_0000 (RP1 UART0).
  - Optional --pi5-sdhci: publishes ravyn-pi5-sdhci at 0x1000fff000 for native
    BCM2712 SDHCI block storage (mounts real macOS Big Sur APFS off microSD!).
  - Optional --framebuffer: queries Pi 5 VideoCore Property Mailbox (0x107c013880)
    in EL2 Stage-1 for a real 1024x768x32 HDMI linear framebuffer, with automatic
    fallback to a 4 MiB reserved upper-RAM framebuffer so IOMFB + WindowServer
    always start cleanly even when headless.
  - Optional --platform-uuid: sets ravyn,platform-uuid for installed APFS boot.
"""
import argparse, json, os, shutil, struct, subprocess, tempfile, uuid
from pathlib import Path

PHYS_BASE = 0x40000000          # 1 GiB (clean upper 7 GiB on Pi 5 8 GB)
MEM_SIZE  = 0x1c0000000         # 7 GiB (0x40000000 .. 0x1ffffffff)
VIRT_BASE = 0xfffffff000000000
STAGE_ADDR = 0x00080000         # kernel_address=0x80000 in config.txt
INITRD_STAGE_PA = 0x08000000    # initramfs ramdisk.img 0x08000000 in config.txt
RP1_UART0_PA = 0x1c00030000     # 40-pin RP1 PL011 UART0 (Pi 5 EEPROM BAR0=0x1c00000000)
VC_MBOX_PA   = 0x107c013880     # BCM2712 VideoCore Property Mailbox
MBOX_BUF_PA  = 0x00070000       # Wait: keep clear of atf@0 (<0x80000)! Use 0x04000000 (64 MiB)!
MBOX_BUF_PA  = 0x04000000       # 64 MiB low RAM (safe from atf@0, kernel_2712, and initramfs)

def align16k(x):
    return (x + 0x3fff) & ~0x3fff

def align64(x):
    return (x + 63) & ~63

def u32(n):
    return struct.pack('<I', n)

def dt_node(name, props=None, children=()):
    props = {'name': name.encode() + b'\0', **(props or {})}
    v = struct.pack('<II', len(props), len(children))
    for k, d in props.items():
        assert len(k) < 32
        v += k.encode().ljust(32, b'\0') + u32(len(d)) + d + b'\0' * ((-len(d)) % 4)
    return v + b''.join(children)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--kernel', type=Path, required=True, help='Mach-O kernel (e.g. kernel-recovery-apfs.candidate)')
    ap.add_argument('--ramdisk', type=Path, help='Optional HFS+ ramdisk image')
    ap.add_argument('--scratch-ramdisk', action='store_true', help='Expose ramdisk without rd=md0')
    ap.add_argument('--out-dir', type=Path, required=True, help='Output TFTP staging directory')
    ap.add_argument('--extra-boot-args', default='', help='Extra XNU boot-args')
    ap.add_argument('--serial-mode', type=int, default=3)
    ap.add_argument('--cpus', type=int, default=1, help='Number of CPUs to enable (1..4)')
    ap.add_argument('--quiet', action='store_true', help='Reduce verbose -v/kprintf serial spam for faster boot')
    ap.add_argument('--phys-base', type=lambda s: int(s, 0), default=PHYS_BASE)
    ap.add_argument('--mem-size', type=lambda s: int(s, 0), default=MEM_SIZE)
    ap.add_argument('--pi5-sdhci', action='store_true', help='Publish native BCM2712 SDHCI (0x1000fff000) in Apple DT')
    ap.add_argument('--framebuffer', action='store_true', help='Enable 1024x768x32 VideoCore HDMI / fallback RAM framebuffer')
    ap.add_argument('--platform-uuid', type=uuid.UUID, help='Optional ravyn,platform-uuid for installed APFS volume matching')
    ap.add_argument('--arm-freq', type=int, default=0, help='Optional Pi 5 firmware arm_freq in MHz (e.g. 2800 for OC)')
    ap.add_argument('--gpu-freq', type=int, default=0, help='Optional Pi 5 firmware v3d_freq in MHz (e.g. 1050 for OC)')
    ap.add_argument('--over-voltage', type=int, default=0, help='Optional Pi 5 firmware over_voltage_delta in uV (e.g. 30000)')
    ap.add_argument('--force-turbo', action='store_true', help='Add force_turbo=1 so BCM2712 holds full configured ARM/V3D clocks')
    ap.add_argument('--no-copy-ramdisk', action='store_true')
    args = ap.parse_args()

    phys_base = args.phys_base
    mem_size = args.mem_size
    fb_width, fb_height, fb_stride, fb_reserve = 1024, 768, 4096, 4 * 1024 * 1024
    fb_fallback_pa = (phys_base + mem_size - fb_reserve) if args.framebuffer else 0
    managed_memsize = (mem_size - fb_reserve) if args.framebuffer else mem_size

    # 1. Parse Mach-O kernel segments and entry point
    kb = args.kernel.read_bytes()
    magic, cpu, sub, typ, ncmd, cmdsize, flags, res = struct.unpack_from('<8I', kb)
    assert (magic, cpu, typ) == (0xfeedfacf, 0x100000c, 2), f'Unexpected Mach-O header: {hex(magic)}'
    segs = []
    pc = None
    off = 32
    for _ in range(ncmd):
        cmd, size = struct.unpack_from('<II', kb, off)
        if cmd == 0x19:
            name, va, vs, fo, fs = struct.unpack_from('<16sQQQQ', kb, off + 8)
            if vs:
                segs.append(dict(name=name.rstrip(b'\0').decode(), va=va, size=vs, fileoff=fo, filesize=fs))
        elif cmd == 5:
            flavor, count = struct.unpack_from('<II', kb, off + 8)
            assert (flavor, count) == (6, 68)
            pc = struct.unpack_from('<Q', kb, off + 272)[0]
        off += size
    assert pc is not None
    lo = min(s['va'] for s in segs)
    hi = max(s['va'] + s['size'] for s in segs)
    flat = bytearray(hi - lo)
    for s in segs:
        flat[s['va'] - lo : s['va'] - lo + s['filesize']] = kb[s['fileoff'] : s['fileoff'] + s['filesize']]

    kernel_pa = phys_base + (lo - VIRT_BASE)
    entry_pa = phys_base + (pc - VIRT_BASE)
    ramdisk_pa = phys_base + align16k(hi - VIRT_BASE)
    ramdisk_size = args.ramdisk.stat().st_size if args.ramdisk else 0
    if ramdisk_size:
        assert ramdisk_size % 0x4000 == 0
    next_pa = ramdisk_pa + ramdisk_size
    args_pa = align16k(next_pa)
    dt_pa = args_pa + 0x4000

    # 2. Build real-Pi-5 Apple Device Tree
    mm = {('Kernel-' + s['name']): struct.pack('<QQ', phys_base + (s['va'] - VIRT_BASE), s['size']) for s in segs}
    if ramdisk_size:
        mm['RAMDisk'] = struct.pack('<QQ', ramdisk_pa, ramdisk_size)
    if args.framebuffer:
        mm['Framebuffer'] = struct.pack('<QQ', fb_fallback_pa, fb_reserve)

    cpunodes = [
        dt_node('cpu0', {
            'device_type': b'cpu\0',
            'compatible': b'arm,cortex-a76\0',
            'state': b'running\0',
            'reg': u32(0),
            'cpu-id': u32(0),
            'cluster-id': u32(0),
            'clock-frequency': u32(2400000000),
            'bus-frequency': u32(250000000),
            'timebase-frequency': u32(54000000),
        })
    ]
    for i in range(1, 4):
        cpunodes.append(dt_node(f'cpu{i}', {
            'device_type': b'cpu\0',
            'compatible': b'arm,cortex-a76\0',
            'state': b'stopped\0',
            'reg': u32(i << 8),
            'cpu-id': u32(i),
            'cluster-id': u32(0),
            'clock-frequency': u32(2400000000),
            'bus-frequency': u32(250000000),
            'timebase-frequency': u32(54000000),
        }))

    chosen_props = {
        'debug-enabled': u32(1),
        'firmware-version': b'ravynos-pi5-silicon-netboot\0',
        'random-seed': os.urandom(64),
        'nvram-proxy-data': (struct.pack('<BBH12s', 0x70, 0, 128, b'common\0\0\0\0\0\0') + b'prev-lang:kbd=en-US:0\0').ljust(2048, b'\0'),
    }

    extra_devices = []
    if args.pi5_sdhci:
        extra_devices.append(dt_node('ravyn-pi5-sdhci', {
            'compatible': b'brcm,bcm2712-sdhci\0',
            'reg': struct.pack('<QQ', 0x1000fff000, 0x1000),
        }))

    root_props = {
        'model': b'Raspberry Pi 5 Model B Rev 1.0\0',
        'compatible': b'ravyn,pi5-core\0',
        'target-type': b'PI5CORE\0',
        '#address-cells': u32(2),
        '#size-cells': u32(2),
    }
    if args.platform_uuid:
        root_props['ravyn,platform-uuid'] = args.platform_uuid.bytes

    dt = dt_node('device-tree', root_props, [
        dt_node('chosen', chosen_props, [dt_node('memory-map', mm)]),
        dt_node('cpus', {'#address-cells': u32(1), '#size-cells': u32(0)}, cpunodes),
        dt_node('arm-io', {
            'device_type': b'ravyn,pi5-core-io\0',
            'ranges': struct.pack('<QQQ', 0, 0x1000000000, 0x1000000000),
            'chip-revision': u32(1),
        }, [
            dt_node('uart10', {
                'compatible': b'arm,pl011\0',
                'reg': struct.pack('<QQ', 0x0c00030000, 0x1000),
            }),
            dt_node('gic', {
                'compatible': b'arm,gic-400\0',
                'reg': struct.pack('<QQQQ', 0x7fff9000, 0x1000, 0x7fffa000, 0x2000),
            }),
        ]),
        *extra_devices,
        dt_node('options', {'prev-lang:kbd': b'en-US:0'}),
        dt_node('defaults', {'kern.maxvnodes': u32(65536)}),
        dt_node('memory', {'device_type': b'memory\0', 'reg': struct.pack('<QQ', phys_base, mem_size)}),
    ])
    assert len(dt) <= 0x4000
    top_of_kernel_data = align16k(dt_pa + len(dt))

    # 3. Build XNU boot_args (736 bytes)
    boot_args = bytearray(736)
    struct.pack_into('<HH', boot_args, 0, 2, 2)  # Revision=2, Version=2
    struct.pack_into('<QQQQ', boot_args, 8, VIRT_BASE, phys_base, managed_memsize, top_of_kernel_data)
    if args.framebuffer:
        # Pre-populate fallback RAM framebuffer; Stage-1 overrides with real VideoCore HDMI PA if available
        struct.pack_into('<6Q', boot_args, 40, fb_fallback_pa, 1, fb_stride, fb_width, fb_height, 32)
    dt_va = VIRT_BASE + (dt_pa - phys_base)
    struct.pack_into('<Q', boot_args, 96, dt_va)
    struct.pack_into('<I', boot_args, 104, len(dt))
    if args.quiet:
        cl = f'debug=0x146 serial={args.serial_mode} cpus={args.cpus} keepsyms=1'.encode('ascii')
    else:
        cl = f'-v debug=0x14e serial={args.serial_mode} kprintf=1 cpus={args.cpus} keepsyms=1'.encode('ascii')
    if args.extra_boot_args:
        cl += b' ' + args.extra_boot_args.encode('ascii')
    if ramdisk_size and not args.scratch_ramdisk:
        cl += b' rd=md0'
    assert len(cl) < 608, f'Command line too long ({len(cl)} >= 608): {cl}'
    boot_args[108 : 108 + len(cl)] = cl
    struct.pack_into('<Q', boot_args, 728, mem_size)

    # 4. Layout of packed kernel_2712.img loaded at STAGE_ADDR (0x80000)
    stage1_size = 0x2000
    kern_off = stage1_size
    kern_len_aligned = align64(len(flat))
    args_off = kern_off + kern_len_aligned
    args_len_aligned = align64(len(boot_args))
    dt_off = args_off + args_len_aligned
    dt_len_aligned = align64(len(dt))
    total_img_size = dt_off + dt_len_aligned

    if ramdisk_size:
        assert STAGE_ADDR + total_img_size < INITRD_STAGE_PA, f'kernel_2712.img overlaps initramfs ({total_img_size} bytes)'

    mbox_asm = ''
    if args.framebuffer:
        mbox_asm = f'''
    /* Query Pi 5 VideoCore Property Mailbox for real 1024x768x32 HDMI framebuffer */
    adr     x0, msg_fb_try
    bl      puts
    ldr     x21, ={hex(MBOX_BUF_PA)}
    adr     x22, mbox_req
    mov     x23, #0
mbox_cp:
    ldr     w0, [x22, x23]
    str     w0, [x21, x23]
    add     x23, x23, #4
    cmp     x23, #144
    b.lo    mbox_cp
    dc      civac, x21
    add     x0, x21, #64
    dc      civac, x0
    add     x0, x21, #128
    dc      civac, x0
    dsb     sy

    ldr     x24, ={hex(VC_MBOX_PA)}
    mov     w25, #0x40000
mbox_wait_tx:
    ldr     w0, [x24, #0x18]
    tbz     w0, #31, mbox_send
    subs    w25, w25, #1
    b.ne    mbox_wait_tx
    b       mbox_fallback
mbox_send:
    orr     w0, w21, #8
    str     w0, [x24, #0x20]
    dsb     sy

    mov     w25, #0x100000
mbox_wait_rx:
    ldr     w0, [x24, #0x18]
    tbnz    w0, #30, mbox_rx_spin
    ldr     w1, [x24, #0x00]
    and     w2, w1, #0xf
    cmp     w2, #8
    b.eq    mbox_got_rx
mbox_rx_spin:
    subs    w25, w25, #1
    b.ne    mbox_wait_rx
    b       mbox_fallback

mbox_got_rx:
    dc      ivac, x21
    add     x0, x21, #64
    dc      ivac, x0
    add     x0, x21, #128
    dc      ivac, x0
    dsb     sy
    ldr     w0, [x21, #4]           /* response code: 0x80000000 = success */
    ldr     w1, =0x80000000
    cmp     w0, w1
    b.ne    mbox_fallback
    ldr     w26, [x21, #112]        /* Allocate Buffer: fb_addr */
    and     w26, w26, #0x3fffffff   /* VC bus alias -> ARM PA */
    ldr     w27, [x21, #132]        /* Get Pitch: fb_stride */
    cbz     w26, mbox_fallback
    cmp     w27, #4096
    b.lo    mbox_fallback
    /* Patch boot_args.Video at args_pa + 40 (v_baseAddr) and + 56 (v_rowBytes) */
    ldr     x1, ={hex(args_pa)}
    uxtw    x2, w26
    str     x2, [x1, #40]
    uxtw    x3, w27
    str     x3, [x1, #56]
    adr     x0, msg_fb_vc
    bl      puts
    uxtw    x0, w26
    bl      puthex64
    adr     x0, msg_pitch
    bl      puts
    uxtw    x0, w27
    bl      puthex64
    adr     x0, msg_nl
    bl      puts
    b       mbox_done

mbox_fallback:
    adr     x0, msg_fb_ram
    bl      puts
mbox_done:
'''

    mbox_data = ''
    if args.framebuffer:
        mbox_data = '''
.balign 16
mbox_req:
    .word 144           /* total buffer size */
    .word 0             /* request code */
    /* Tag 0: Set physical W/H (offset 8) */
    .word 0x00048003, 8, 8, 1024, 768
    /* Tag 1: Set virtual W/H (offset 28) */
    .word 0x00048004, 8, 8, 1024, 768
    /* Tag 2: Set virtual offset (offset 48) */
    .word 0x00048009, 8, 8, 0, 0
    /* Tag 3: Set depth = 32 (offset 68) */
    .word 0x00048005, 4, 4, 32
    /* Tag 4: Set pixel order = 0 (BGR -> x8r8g8b8) (offset 84) */
    .word 0x00048006, 4, 4, 0
    /* Tag 5: Allocate buffer align 4096 (offset 100 -> resp at 112=addr, 116=size) */
    .word 0x00040001, 8, 4, 4096, 0
    /* Tag 6: Get pitch (offset 120 -> resp at 132=pitch) */
    .word 0x00040008, 4, 4, 0
    /* End tag (offset 136) */
    .word 0, 0
msg_fb_try:  .asciz "Requesting 1024x768x32 VideoCore HDMI framebuffer...\\r\\n"
msg_fb_vc:   .asciz "VC_MBOX_FB PA="
msg_pitch:   .asciz " PITCH="
msg_fb_ram:  .asciz "VC_MBOX headless/fallback -> using 4 MiB reserved upper RAM framebuffer\\r\\n"
'''

    asm = f'''
.section .text.boot, "ax"
.global _start
_start:
    /* 64-byte ARM64 Linux Image header */
    b       real_start
    .word   0
    .quad   0x80000
    .quad   {hex(total_img_size)}
    .quad   0x0a
    .quad   0
    .quad   0
    .quad   0
    .ascii  "ARM\\x64"
    .word   0

real_start:
    msr     daifset, #0xf
    mrs     x19, mpidr_el1
    and     x19, x19, #0xffffff
    cbnz    x19, park_cpu

    ldr     x20, ={hex(RP1_UART0_PA)}
    adr     x0, msg_banner
    bl      puts

    adr     x0, msg_el
    bl      puts
    mrs     x0, CurrentEL
    lsr     x0, x0, #2
    bl      puthex64
    adr     x0, msg_sctlr2
    bl      puts
    mrs     x0, sctlr_el2
    bl      puthex64
    adr     x0, msg_nl
    bl      puts

    /* 1. Copy kernel-memory.bin -> kernel_pa */
    adr     x0, msg_copy_k
    bl      puts
    adr     x10, _start
    ldr     x11, ={hex(kern_off)}
    add     x0, x10, x11
    ldr     x1, ={hex(kernel_pa)}
    ldr     x2, ={hex(kern_len_aligned)}
    bl      copy64

    /* 2. Copy boot-args.bin -> args_pa */
    adr     x10, _start
    ldr     x11, ={hex(args_off)}
    add     x0, x10, x11
    ldr     x1, ={hex(args_pa)}
    ldr     x2, ={hex(args_len_aligned)}
    bl      copy64

    /* 3. Copy device-tree.bin -> dt_pa */
    adr     x10, _start
    ldr     x11, ={hex(dt_off)}
    add     x0, x10, x11
    ldr     x1, ={hex(dt_pa)}
    ldr     x2, ={hex(dt_len_aligned)}
    bl      copy64

    /* 4. Copy initramfs (if ramdisk_size > 0) from INITRD_STAGE_PA -> ramdisk_pa */
    ldr     x2, ={hex(ramdisk_size)}
    cbz     x2, skip_rd
    adr     x0, msg_copy_rd
    bl      puts
    ldr     x0, ={hex(INITRD_STAGE_PA)}
    ldr     x1, ={hex(ramdisk_pa)}
    ldr     x2, ={hex(ramdisk_size)}
    bl      copy64
skip_rd:
    /* 4b. Install permanent EL2->EL1 PSCI secondary CPU trampoline at 0x04080000 */
    adr     x0, secondary_trampoline
    ldr     x1, =0x04080000
    mov     x2, #256
    bl      copy64
    ldr     x0, =0x04080000
    dc      cvac, x0
    add     x0, x0, #64
    dc      cvac, x0
    add     x0, x0, #64
    dc      cvac, x0
    add     x0, x0, #64
    dc      cvac, x0
    dsb     sy
{mbox_asm}
    /* Clean D-cache to PoC & invalidate I-cache */
    adr     x0, msg_flush
    bl      puts
    ldr     x0, ={hex(kernel_pa)}
    ldr     x1, ={hex(top_of_kernel_data)}
flush_loop:
    dc      cvac, x0
    add     x0, x0, #64
    cmp     x0, x1
    b.lo    flush_loop
    dsb     sy
    ic      iallu
    dsb     sy
    isb

    adr     x0, msg_jump
    bl      puts

    mrs     x22, CurrentEL
    lsr     x22, x22, #2
    cmp     x22, #2
    b.ne    enter_xnu

    mov     x1, #0x80000000
    msr     hcr_el2, x1
    msr     vttbr_el2, xzr
    mov     x1, #3
    msr     cnthctl_el2, x1
    msr     cntvoff_el2, xzr
    msr     cptr_el2, xzr
    msr     hstr_el2, xzr
    mov     x1, #0x300000
    msr     cpacr_el1, x1
    ldr     x1, =0x00c50838
    msr     sctlr_el1, x1
    mov     x1, #0x3c5
    msr     spsr_el2, x1
    adr     x1, enter_xnu
    msr     elr_el2, x1
    isb
    eret

enter_xnu:
    ldr     x0, ={hex(args_pa)}
    ldr     x1, ={hex(entry_pa)}
    br      x1

park_cpu:
    wfi
    b       park_cpu

/* Position-independent 100% self-contained EL2->EL1 PSCI secondary CPU trampoline
 * Copied to permanent low RAM 0x04080000 by CPU0 Stage-1.
 * TF-A PSCI CPU_ON enters here at EL2 with x0 = PA of 24B handoff struct (start_cpu_pa, boot_args_pa, cpu_data_pa). */
.balign 64
secondary_trampoline:
    msr     daifset, #0xf
    ldr     x19, [x0, #0]
    ldr     x20, [x0, #8]
    ldr     x21, [x0, #16]
    mrs     x2, CurrentEL
    lsr     x2, x2, #2
    cmp     x2, #2
    b.ne    sec_enter_el1
    mov     x1, #0x80000000
    msr     hcr_el2, x1
    msr     vttbr_el2, xzr
    mov     x1, #3
    msr     cnthctl_el2, x1
    msr     cntvoff_el2, xzr
    msr     cptr_el2, xzr
    msr     hstr_el2, xzr
    mov     x1, #0x300000
    msr     cpacr_el1, x1
    mov     x1, #0x0838
    movk    x1, #0x00c5, lsl #16
    msr     sctlr_el1, x1
    mov     x1, #0x3c5
    msr     spsr_el2, x1
    msr     elr_el2, x19
    isb
    eret
sec_enter_el1:
    br      x19
.balign 64

copy64:
    cbz     x2, copy64_done
copy64_loop:
    ldp     x3, x4, [x0], #16
    ldp     x5, x6, [x0], #16
    ldp     x7, x8, [x0], #16
    ldp     x9, x12, [x0], #16
    stp     x3, x4, [x1], #16
    stp     x5, x6, [x1], #16
    stp     x7, x8, [x1], #16
    stp     x9, x12, [x1], #16
    subs    x2, x2, #64
    b.ne    copy64_loop
copy64_done:
    ret

puts:
    mov     x13, x30
puts_loop:
    ldrb    w1, [x0], #1
    cbz     w1, puts_done
    bl      putc
    b       puts_loop
puts_done:
    ret     x13

putc:
    mov     w2, #0x40000
putc_wait:
    ldr     w3, [x20, #0x18]
    tbz     w3, #5, putc_send
    subs    w2, w2, #1
    b.ne    putc_wait
putc_send:
    str     w1, [x20, #0x00]
    ret

puthex64:
    mov     x14, x30
    mov     x15, x0
    mov     w1, #'0'
    bl      putc
    mov     w1, #'x'
    bl      putc
    mov     x16, #60
hex_loop:
    lsr     x17, x15, x16
    and     x17, x17, #0xf
    cmp     x17, #10
    b.lo    hex_dig
    add     w1, w17, #('A' - 10)
    b       hex_emit
hex_dig:
    add     w1, w17, #'0'
hex_emit:
    bl      putc
    subs    x16, x16, #4
    b.ge    hex_loop
    ret     x14

msg_banner:  .asciz "\\r\\n=== RAVYN PI5 SILICON STAGE-1 XNU LOADER ===\\r\\n"
msg_el:      .asciz "EL="
msg_sctlr2:  .asciz " SCTLR_EL2="
msg_copy_k:  .asciz "Copying XNU kernel + boot_args + DT to upper DDR...\\r\\n"
msg_copy_rd: .asciz "Copying RAMDisk from 0x08000000 to upper DDR...\\r\\n"
msg_flush:   .asciz "Cleaning caches...\\r\\n"
msg_jump:    .asciz "Dropping EL2->EL1 and entering REAL XNU on BCM2712!\\r\\n"
msg_nl:      .asciz "\\r\\n"
{mbox_data}
'''

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / 'stage1.S').write_text(asm)
        subprocess.run(['/usr/bin/clang', '-target', 'aarch64-none-elf', '-mcpu=cortex-a76',
                        '-c', str(td / 'stage1.S'), '-o', str(td / 'stage1.o')], check=True)
        subprocess.run(['/usr/bin/ld.lld', '--image-base=0', '-Ttext=0x80000', '-e', '_start',
                        str(td / 'stage1.o'), '-o', str(td / 'stage1.elf')], check=True)
        subprocess.run(['/usr/bin/llvm-objcopy', '-O', 'binary',
                        str(td / 'stage1.elf'), str(td / 'stage1.bin')], check=True)
        s1 = (td / 'stage1.bin').read_bytes()
        assert len(s1) <= stage1_size, f'stage1 too big: {len(s1)}'

    out_img = bytearray(total_img_size)
    out_img[0 : len(s1)] = s1
    out_img[kern_off : kern_off + len(flat)] = flat
    out_img[args_off : args_off + len(boot_args)] = boot_args
    out_img[dt_off : dt_off + len(dt)] = dt

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / 'kernel_2712.img').write_bytes(out_img)

    if args.ramdisk and not args.no_copy_ramdisk:
        shutil.copyfile(args.ramdisk, args.out_dir / 'ramdisk.img')

    cfg_lines = [
        'os_check=0',
        'arm_64bit=1',
        'enable_rp1_uart=1',
        'pciex4_reset=0',
        'enable_uart=1',
        'uart_2ndstage=1',
    ]
    if args.framebuffer:
        cfg_lines += [
            'hdmi_force_hotplug=1',
            'framebuffer_width=1024',
            'framebuffer_height=768',
            'framebuffer_depth=32',
            'framebuffer_ignore_alpha=1',
        ]
    if args.arm_freq:
        cfg_lines.append(f'arm_freq={args.arm_freq}')
    if args.gpu_freq:
        cfg_lines.append(f'v3d_freq={args.gpu_freq}')
    if args.over_voltage:
        cfg_lines.append(f'over_voltage_delta={args.over_voltage}')
    if args.force_turbo:
        cfg_lines.append('force_turbo=1')
        cfg_lines.append('usb_max_current_enable=1')
    cfg_lines += [
        'kernel=kernel_2712.img',
        f'kernel_address={hex(STAGE_ADDR)}',
    ]
    if ramdisk_size:
        cfg_lines.append(f'initramfs ramdisk.img {hex(INITRD_STAGE_PA)}')
    (args.out_dir / 'config.txt').write_text('\n'.join(cfg_lines) + '\n')

    summary = {
        'phys_base': hex(phys_base),
        'mem_size': hex(mem_size),
        'managed_memsize': hex(managed_memsize),
        'kernel_pa': hex(kernel_pa),
        'entry_pa': hex(entry_pa),
        'ramdisk_pa': hex(ramdisk_pa) if ramdisk_size else None,
        'ramdisk_bytes': ramdisk_size,
        'boot_args_pa': hex(args_pa),
        'dt_pa': hex(dt_pa),
        'dt_va': hex(dt_va),
        'top_of_kernel_data': hex(top_of_kernel_data),
        'pi5_sdhci': args.pi5_sdhci,
        'framebuffer_fallback_pa': hex(fb_fallback_pa) if args.framebuffer else None,
        'platform_uuid': str(args.platform_uuid) if args.platform_uuid else None,
        'kernel_2712_bytes': len(out_img),
        'boot_args_cmdline': cl.decode('ascii'),
    }
    (args.out_dir / 'pi5-netboot-manifest.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))

if __name__ == '__main__':
    main()
