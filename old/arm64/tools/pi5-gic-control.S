/* Standalone model test, not Darwin. Require a real PPI30 exception/EOI. */
.global _start
.section .text
_start:
    mov x0, #0x80000000
    msr hcr_el2, x0
    mov x0, #3
    msr cnthctl_el2, x0
    msr cntvoff_el2, xzr
    msr cptr_el2, xzr
    mov x0, #0x90000
    msr sp_el1, x0
    mov x0, #0x3c5
    msr spsr_el2, x0
    adr x0, at_el1
    msr elr_el2, x0
    eret
at_el1:
    ldr x20, =0x107d001000
    mov w0, #0x70
    str w0, [x20, #0x2c]
    mov w0, #0x301
    str w0, [x20, #0x30]
    adr x0, vectors
    msr vbar_el1, x0
    ldr x18, =0x107fff9000
    ldr x19, =0x107fffa000
    str wzr, [x18]
    mov w0, #0xff
    str w0, [x19, #4]
    str wzr, [x19, #8]
    mov w0, #0xa0
    strb w0, [x18, #0x41e]
    mov w0, #0x40000000
    str w0, [x18, #0x100]
    mov w0, #1
    str w0, [x19]
    str w0, [x18]
    dsb sy
    isb
    mrs x0, cntpct_el0
    mov x1, #54000
    add x0, x0, x1
    msr cntp_cval_el0, x0
    mov x0, #1
    msr cntp_ctl_el0, x0
    msr daifclr, #2
    isb
wait_irq:
    adr x1, irq_seen
    ldr w0, [x1]
    cbnz w0, passed
    wfi
    b wait_irq
passed:
    adr x21, message
put_loop:
    ldrb w22, [x21], #1
    cbz w22, finish
put_wait:
    ldr w0, [x20, #0x18]
    tbnz w0, #5, put_wait
    str w22, [x20]
    b put_loop
finish:
    mov x0, #0x20
    adr x1, exit_block
    hlt #0xf000
halt: wfi
    b halt
irq_handler:
    ldr w0, [x19, #0xc]
    and w1, w0, #0x3ff
    cmp w1, #30
    b.ne halt
    msr cntp_ctl_el0, xzr
    dsb sy
    str w0, [x19, #0x10]
    adr x1, irq_seen
    mov w0, #1
    str w0, [x1]
    eret
message: .asciz "RAVYN PI5 CORE CONTROL: real GICv2 PPI30 interrupt and EOI passed (not Darwin)\n"
.balign 8
exit_block: .quad 0x20026, 0
irq_seen: .word 0
.balign 2048
vectors:
    .space 0x280
    b irq_handler
    .space 0x800-0x284