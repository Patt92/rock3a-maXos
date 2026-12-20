from pathlib import Path
import subprocess,os,json,hashlib
r=Path('/mnt/build/ravynOS');a=r/'arm64';out=a/'build/bigsur-child';out.mkdir(exist_ok=False)
s=(a/'tools/init-probe.S').read_text();needle='    mov x0, #1\n    adrp x1, message@PAGE';assert s.count(needle)==1
block='''    mov x16, #2
    svc #0x80
    b.cs failure
    cbnz x1, apple_child
    mov x24, x0
    mov x0, x24
    adrp x1, child_status@PAGE
    add x1, x1, child_status@PAGEOFF
    mov x2, #0
    mov x3, #0
    mov x16, #7
    svc #0x80
    b.cs failure
    adrp x20, child_status@PAGE
    add x20, x20, child_status@PAGEOFF
    ldr w20, [x20]
    adrp x21, wait_result@PAGE
    add x21, x21, wait_result@PAGEOFF
    add x21, x21, #WAIT_HEX_OFFSET
    mov x22, #12
    adrp x23, hex_chars@PAGE
    add x23, x23, hex_chars@PAGEOFF
status_digits:
    lsr w25, w20, w22
    and w25, w25, #15
    ldrb w25, [x23, x25]
    strb w25, [x21], #1
    subs x22, x22, #4
    b.ge status_digits
    mov x0, #1
    adrp x1, wait_result@PAGE
    add x1, x1, wait_result@PAGEOFF
    mov x2, #WAIT_LEN
    mov x16, #4
    svc #0x80
'''
wait='RAVYN BIG SUR: child wait status=0x0000\n';block=block.replace('WAIT_HEX_OFFSET',str(wait.index('0000'))).replace('WAIT_LEN',str(len(wait)));s=s.replace(needle,block+needle)
s+='''
.text
apple_child:
    adrp x0, apple_path@PAGE
    add x0, x0, apple_path@PAGEOFF
    adrp x1, apple_argv@PAGE
    add x1, x1, apple_argv@PAGEOFF
    mov x2, #0
    mov x16, #59
    svc #0x80
    /* Preserve actual exec errno as the child's exit status. */
    mov x16, #1
    svc #0x80
    b apple_child
.section __TEXT,__const
apple_path: .asciz "/bin/echo"
apple_arg: .asciz "RAVYN APPLE BIG SUR ECHO EXECUTED"
hex_chars: .ascii "0123456789abcdef"
.data
.p2align 3
apple_argv: .quad apple_path,apple_arg,0
child_status: .quad 0
wait_result: .ascii '''+json.dumps(wait)+'\n'
(out/'init.S').write_text(s)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-c',str(out/'init.S'),'-o',str(out/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(out/'init'),str(out/'init.o')],env=e,check=True)
img=a/'images/bigsur-child-01.hfs';assert not img.exists()
with img.open('xb') as f:f.truncate(768*1024*1024)
subprocess.run([str(a/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-v','RavynBigSurChild',str(img)],check=True)
tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
for d in ['/dev','/sbin','/bin','/usr','/usr/lib','/System','/System/Library','/System/Library/dyld']:subprocess.run([tool,str(img),'mkdir',d],check=True)
rows=[]
for src,dst in [(out/'init','/sbin/launchd'),(a/'build/bigsur-base/bin/echo','/bin/echo'),(a/'build/bigsur-base/usr/lib/dyld','/usr/lib/dyld'),(a/'build/bigsur-base/System/Library/dyld/dyld_shared_cache_arm64e','/System/Library/dyld/dyld_shared_cache_arm64e')]:
 subprocess.run([tool,str(img),'add',str(src),dst],check=True);subprocess.run([tool,str(img),'chmod','755',dst],check=True);rows.append({'path':dst,'sha256':hashlib.sha256(src.read_bytes()).hexdigest()})
(a/'logs/bigsur-child-root.json').write_text(json.dumps(rows,indent=2));print(img)