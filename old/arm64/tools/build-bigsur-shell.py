from pathlib import Path
import subprocess,os,json,shutil
r=Path('/mnt/build/ravynOS');a=r/'arm64';out=a/'build/bigsur-shell';out.mkdir(exist_ok=False)
s=(a/'build/bigsur-child/init.S').read_text().replace('apple_path: .asciz "/bin/echo"','apple_path: .asciz "/bin/bash"')
script='set -e; printf "RAVYN APPLE BASH VERSION=%s\\n" "$BASH_VERSION"; v=$((6*7)); test "$v" = 42; /bin/echo RAVYN APPLE EXTERNAL ECHO; /bin/ls /bin; printf "RAVYN APPLE SHELL COMPLETE\\n"; exit 0'
s=s.replace('apple_arg: .asciz "RAVYN APPLE BIG SUR ECHO EXECUTED"','apple_mode: .asciz "-c"\napple_arg: .asciz '+json.dumps(script)).replace('apple_argv: .quad apple_path,apple_arg,0','apple_argv: .quad apple_path,apple_mode,apple_arg,0');(out/'init.S').write_text(s)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-c',str(out/'init.S'),'-o',str(out/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(out/'init'),str(out/'init.o')],env=e,check=True)
img=a/'images/bigsur-shell-01.hfs';assert not img.exists();shutil.copyfile(a/'images/bigsur-child-01.hfs',img);tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
subprocess.run([tool,str(img),'rm','/sbin/launchd'],check=True)
for src,dst in [(out/'init','/sbin/launchd')]+[(a/'build/bigsur-base/bin'/n,'/bin/'+n) for n in ['bash','sh','ls','cat']]:
 subprocess.run([tool,str(img),'add',str(src),dst],check=True);subprocess.run([tool,str(img),'chmod','755',dst],check=True)