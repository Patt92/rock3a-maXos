from pathlib import Path
import subprocess,os,shutil
r=Path('/mnt/build/ravynOS');a=r/'arm64';out=a/'build/bigsur-repeat';out.mkdir(exist_ok=True)
s=(a/'build/bigsur-child/init.S').read_text()
needle='    mov x16, #2\n    svc #0x80';assert s.count(needle)==1
s=s.replace(needle,'''    mov x26, #3
    mov x28, #0x1234
    mov x27, #0x5678
    pacib x28, x27
fork_repeat:
    mov x22, x28
    autib x22, x27
    mov x23, #0x1234
    cmp x22, x23
    b.ne failure
'''+needle)
needle='    adrp x1, message@PAGE';pos=s.index(needle);pos=s.rfind('    mov x0, #1',0,pos)
s=s[:pos]+'''    cmp w20, #0
    b.ne failure
    subs x26, x26, #1
    b.ne fork_repeat
'''+s[pos:]
s=s.replace('apple_child:\n','''apple_child:
    mov x22, x28
    autib x22, x27
    mov x23, #0x1234
    cmp x22, x23
    b.ne failure
''')
(out/'init.S').write_text(s)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-march=armv8.3-a','-c',str(out/'init.S'),'-o',str(out/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(out/'init'),str(out/'init.o')],env=e,check=True)
img=a/'images/bigsur-repeat-01.hfs';assert not img.exists();shutil.copyfile(a/'images/bigsur-child-01.hfs',img)
tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
subprocess.run([tool,str(img),'rm','/sbin/launchd'],check=True);subprocess.run([tool,str(img),'add',str(out/'init'),'/sbin/launchd'],check=True);subprocess.run([tool,str(img),'chmod','755','/sbin/launchd'],check=True)