/* ARM loader transport marker only; the following jump enters the real kernel. */
.global _start
.section .text
_start:
    mrs x0, mpidr_el1
    and x0, x0, #0xff
    cbnz x0, park
    ldr x20, =0x3f215000
    mov w1, #1
    str w1, [x20, #4]
    mov w1, #3
    str w1, [x20, #0x4c]
    str w1, [x20, #0x60]
    adr x21, message
print_loop:
    ldrb w22, [x21], #1
    cbz w22, print_el
wait_tx:
    ldr w1, [x20, #0x54]
    tbz w1, #5, wait_tx
    str w22, [x20, #0x40]
    b print_loop
print_el:
    mrs x22, CurrentEL
    lsr x22, x22, #2
    add w1, w22, #48
    str w1, [x20, #0x40]
    mov w1, #10
    str w1, [x20, #0x40]
    cmp x22, #3
    b.eq from_el3
    cmp x22, #2
    b.eq from_el2
    b enter_kernel
from_el3:
    mov x1, #0x501
    msr scr_el3, x1
    mov x1, #0x3c9
    msr spsr_el3, x1
    adr x1, from_el2
    msr elr_el3, x1
    eret
from_el2:
    mov x1, #0x80000000
    msr hcr_el2, x1
    mov x1, #3
    msr cnthctl_el2, x1
    msr cntvoff_el2, xzr
    msr cptr_el2, xzr
    mov x1, #0x300000
    msr cpacr_el1, x1
    mov x1, #0x3c5
    msr spsr_el2, x1
    adr x1, enter_kernel
    msr elr_el2, x1
    eret
enter_kernel:
    ldr x0, =0x100000
    ldr x1, =0x728a488
    br x1
park:
    wfi
    b park
message: .asciz "RAVYN LOADER: entering real ARM64 Darwin kernel; EL="
