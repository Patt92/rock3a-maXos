from pathlib import Path
import subprocess,os,json
r=Path('/mnt/build/ravynOS');a=r/'arm64';out=a/'build/pauth-init';out.mkdir(exist_ok=True)
s=(a/'tools/init-probe.S').read_text();needle='    mov x0, #1\n    adrp x1, message@PAGE';assert s.count(needle)==1
checks=''
for op,auth in [('pacia','autia'),('pacib','autib'),('pacda','autda'),('pacdb','autdb')]:
 checks+=f'''    mov x20, #0x1234
    mov x21, #0x5678
    mov x22, x20
    {op} x22, x21
    mov x23, x22
    {auth} x23, x21
    cmp x23, x20
    b.ne failure
    eor x22, x22, #(1 << 54)
    {auth} x22, x21
    cmp x22, x20
    b.eq failure
'''
checks+='''    mov x20, #0x1234
    mov x21, #0x5678
    pacga x22, x20, x21
    pacga x23, x20, x21
    cmp x22, x23
    b.ne failure
    mov x21, #0x5679
    pacga x23, x20, x21
    cmp x22, x23
    b.eq failure
    mov x0, #1
    adrp x1, auth_message@PAGE
    add x1, x1, auth_message@PAGEOFF
    mov x2, #AUTH_LEN
    mov x16, #4
    svc #0x80
    b.cs failure
'''
message='RAVYN PAUTH: IA/IB/DA/DB round trips and tamper rejection; GA determinism passed\n';checks=checks.replace('AUTH_LEN',str(len(message)))
s=s.replace(needle,checks+needle);s+='\n.section __TEXT,__const\nauth_message: .ascii '+json.dumps(message)+'\n';(out/'init.S').write_text(s)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-march=armv8.3-a','-c',str(out/'init.S'),'-o',str(out/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(out/'init'),str(out/'init.o')],env=e,check=True)
img=a/'images/pauth-init-01.hfs';assert not img.exists()
with img.open('xb') as f:f.truncate(32*1024*1024)
subprocess.run([str(a/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-v','RavynPAuthTest',str(img)],check=True)
tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
for d in ['/dev','/sbin']:subprocess.run([tool,str(img),'mkdir',d],check=True)
subprocess.run([tool,str(img),'add',str(out/'init'),'/sbin/launchd'],check=True);subprocess.run([tool,str(img),'chmod','755','/sbin/launchd'],check=True)