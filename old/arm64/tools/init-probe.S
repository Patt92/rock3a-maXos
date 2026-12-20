/* Independent static Darwin ARM64 PID 1 diagnostic. No libc or dyld. */
.text
.globl _start
.p2align 2
_start:
    mov x16, #20
    svc #0x80
    cmp x0, #1
    b.ne failure
    adrp x0, console@PAGE
    add x0, x0, console@PAGEOFF
    mov x1, #2
    mov x2, #0
    mov x16, #5
    svc #0x80
    b.cs failure
    mov x19, x0
    mov x1, #1
    mov x16, #90
    svc #0x80
    b.cs failure
    mov x0, x19
    mov x1, #2
    mov x16, #90
    svc #0x80
    b.cs failure
    /* Exercise copyin's fault recovery against an unmapped user page. */
    mov x0, #1
    mov x1, #0x20000
    mov x2, #1
    mov x16, #4
    svc #0x80
    b.cc failure
    cmp x0, #14
    b.ne failure
    /* Exercise kernel-to-user copying through gettimeofday. */
    adrp x0, now@PAGE
    add x0, x0, now@PAGEOFF
    mov x1, #0
    mov x2, #0
    mov x16, #116
    svc #0x80
    b.cs failure
    mov x0, #1
    adrp x1, message@PAGE
    add x1, x1, message@PAGEOFF
    mov x2, #101
    mov x16, #4
    svc #0x80
    b.cs failure
loop:
    mov x0, #0
    mov x1, #0
    mov x2, #0
    mov x3, #0
    adrp x4, timeout@PAGE
    add x4, x4, timeout@PAGEOFF
    mov x16, #93
    svc #0x80
    b.cs failure
    mov x16, #20
    svc #0x80
    cmp x0, #1
    b.ne failure
    mov x0, #1
    adrp x1, heartbeat@PAGE
    add x1, x1, heartbeat@PAGEOFF
    mov x2, #26
    mov x16, #4
    svc #0x80
    b.cs failure
    b loop
failure:
    mov x0, #111
    mov x16, #1
    svc #0x80
    b failure
.section __TEXT,__const
console: .asciz "/dev/console"
message: .ascii "RAVYN ARM USERSPACE: static ARM64 init running; getpid=1; open/dup2/write/gettimeofday/EFAULT passed\n"
message_end:
heartbeat: .ascii "RAVYN ARM USERSPACE: tick\n"
.data
.p2align 3
timeout: .quad 1,0
now: .quad 0,0
