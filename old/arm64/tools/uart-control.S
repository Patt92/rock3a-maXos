/* QEMU transport/CPU control only. This program is not Darwin. */
.global _start
.section .text
_start:
    mov x20, #0x09000000
    mov w3, #0
    str w3, [x20, #0x30]
    mov w3, #0x70
    str w3, [x20, #0x2c]
    mov w3, #0x301
    str w3, [x20, #0x30]
    adr x21, message
1:  ldrb w22, [x21], #1
    cbz w22, 3f
2:  ldr w3, [x20, #0x18]
    tbnz w3, #5, 2b
    str w22, [x20]
    b 1b
3:  mrs x22, CurrentEL
    lsr x22, x22, #2
    add w22, w22, #48
    str w22, [x20]
    mov w22, #10
    str w22, [x20]
    mov x0, #0x20
    adr x1, exit_block
    hlt #0xf000
4:  wfi
    b 4b
message: .asciz "RAVYN ARM64 VM UART CONTROL (not Darwin) EL="
.balign 8
exit_block: .quad 0x20026, 0
