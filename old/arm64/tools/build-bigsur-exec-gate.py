from pathlib import Path
import subprocess,os,hashlib,json
r=Path('/mnt/build/ravynOS');a=r/'arm64';out=a/'build/bigsur-exec-gate';out.mkdir(exist_ok=False)
s=(a/'tools/init-probe.S').read_text();needle='    mov x0, #1\n    adrp x1, message@PAGE';assert s.count(needle)==1
s=s.replace(needle,'''    adrp x0, apple_path@PAGE
    add x0, x0, apple_path@PAGEOFF
    adrp x1, apple_argv@PAGE
    add x1, x1, apple_argv@PAGEOFF
    mov x2, #0
    mov x16, #59
    svc #0x80
    b.cc failure
    cmp x0, #86
    b.ne failure
    mov x0, #1
    adrp x1, architecture_result@PAGE
    add x1, x1, architecture_result@PAGEOFF
    mov x2, #ARCH_RESULT_LENGTH
    mov x16, #4
    svc #0x80
    b.cs failure
'''+needle)
message='RAVYN BIG SUR: unmodified Apple arm64e echo rejected with EBADARCH=86\n';s=s.replace('ARCH_RESULT_LENGTH',str(len(message)))
s+='\n.section __TEXT,__const\napple_path: .asciz "/bin/echo"\napple_arg: .asciz "RAVYN APPLE BIG SUR ECHO"\narchitecture_result: .ascii '+json.dumps(message)+'\n.data\n.p2align 3\napple_argv: .quad apple_path,apple_arg,0\n'
(out/'init.S').write_text(s)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-c',str(out/'init.S'),'-o',str(out/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(out/'init'),str(out/'init.o')],env=e,check=True)
img=a/'images/bigsur-exec-gate-01.hfs';assert not img.exists()
with img.open('xb') as f:f.truncate(32*1024*1024)
subprocess.run([str(a/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-v','RavynBigSurGate',str(img)],check=True)
tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
for d in ['/dev','/sbin','/bin','/usr','/usr/lib']:subprocess.run([tool,str(img),'mkdir',d],check=True)
for src,dst in [(out/'init','/sbin/launchd'),(a/'build/bigsur-base/bin/echo','/bin/echo'),(a/'build/bigsur-base/usr/lib/dyld','/usr/lib/dyld')]:
 subprocess.run([tool,str(img),'add',str(src),dst],check=True);subprocess.run([tool,str(img),'chmod','755',dst],check=True)
print(img)