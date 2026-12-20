from pathlib import Path
import subprocess,os,json
r=Path('/mnt/build/ravynOS');a=r/'arm64';d=a/'build/pthread-auth-test';d.mkdir(exist_ok=False);s=(a/'tools/init-probe.S').read_text();needle='    mov x0, #1\n    adrp x1, message@PAGE'
block='''    mov x26, #0
next_auth_child:
    mov x16, #2
    svc #0x80
    b.cs failure
    cbnz x1, auth_child
    mov x24, x0
wait_auth_child:
    mov x0, x24
    adrp x1, auth_status@PAGE
    add x1, x1, auth_status@PAGEOFF
    mov x2, #0
    mov x3, #0
    mov x16, #7
    svc #0x80
    b.cc auth_reaped
    cmp x0, #4
    b.eq wait_auth_child
    b failure
auth_reaped:
    adrp x20, auth_status@PAGE
    add x20, x20, auth_status@PAGEOFF
    ldr w20, [x20]
    cbnz x26, expect_auth_fault
    cbnz w20, failure
    mov x26, #1
    b next_auth_child
expect_auth_fault:
    and w20, w20, #0x7f
    cmp w20, #11
    b.ne failure
    mov x0, #1
    adrp x1, auth_pass@PAGE
    add x1, x1, auth_pass@PAGEOFF
    mov x2, #AUTH_LEN
    mov x16, #4
    svc #0x80
    b.cs failure
'''
msg='RAVYN PTHREAD AUTH: signed entry runs; tampered entry child SIGSEGV; PID1 survives\n';s=s.replace(needle,block.replace('AUTH_LEN',str(len(msg)))+needle)
s+='''
.text
auth_child:
    adrp x0, auth_entry@PAGE
    add x0, x0, auth_entry@PAGEOFF
    paciza x0
    cbz x26, register_auth_entry
    eor x0, x0, #(1 << 54)
register_auth_entry:
    mov x1, x0
    mov x2, #4096
    mov x3, #0
    mov x4, #0
    mov x5, #0
    mov x6, #0
    mov x16, #366
    svc #0x80
    b.cs auth_fail
    mov x0, #0
    mov x1, #0
    adrp x2, auth_stack_top@PAGE
    add x2, x2, auth_stack_top@PAGEOFF
    adrp x3, auth_self@PAGE
    add x3, x3, auth_self@PAGEOFF
    mov x4, #0x1000000
    mov x16, #360
    svc #0x80
    b.cs auth_fail
    mov x0, #0
    mov x1, #0
    mov x2, #0
    mov x3, #0
    mov x4, #0
    mov x16, #93
    svc #0x80
    b auth_fail
auth_entry:
    mov x0, #0
    mov x16, #1
    svc #0x80
    b auth_entry
auth_fail:
    mov x0, #99
    mov x16, #1
    svc #0x80
    b auth_fail
.section __TEXT,__const
auth_pass: .ascii '''+json.dumps(msg)+'''
.data
.p2align 4
auth_status: .quad 0
auth_self: .space 4096
auth_stack: .space 16384
auth_stack_top:
'''
(d/'init.S').write_text(s);subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-march=armv8.3-a','-c',str(d/'init.S'),'-o',str(d/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib');subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(d/'init'),str(d/'init.o')],env=e,check=True)
img=a/'images/pthread-auth-test-01.hfs';assert not img.exists()
with img.open('xb') as f:f.truncate(32*1024*1024)
subprocess.run([str(a/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-v','RavynThreadAuth',str(img)],check=True);t=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
for path in ['/sbin','/dev']:subprocess.run([t,str(img),'mkdir',path],check=True)
subprocess.run([t,str(img),'add',str(d/'init'),'/sbin/launchd'],check=True);subprocess.run([t,str(img),'chmod','755','/sbin/launchd'],check=True)