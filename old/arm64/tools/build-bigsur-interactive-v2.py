from pathlib import Path
import subprocess,os,shutil
r=Path('/mnt/build/ravynOS');a=r/'arm64';out=a/'build/bigsur-interactive-v2';out.mkdir(exist_ok=False)
s=(a/'build/bigsur-shell/init.S').read_text();s=s.replace('    mov x1, #2\n    mov x2, #0\n    mov x16, #5','    mov x1, #2\n    movk x1, #2, lsl #16 /* O_NOCTTY: child acquires the controlling terminal. */\n    mov x2, #0\n    mov x16, #5',1)
s=s.replace('    mov x19, x0\n','''    mov x19, x0
    mov x1, #0
    mov x16, #90
    svc #0x80
    b.cs failure
    mov x0, x19
''',1)
s=s.replace('    mov x0, x24\n    adrp x1, child_status@PAGE', 'wait_again:\n    mov x0, x24\n    adrp x1, child_status@PAGE')
s=s.replace('    mov x16, #7\n    svc #0x80\n    b.cs failure', '    mov x16, #7\n    svc #0x80\n    b.cc wait_done\n    cmp x0, #4\n    b.eq wait_again\n    b failure\nwait_done:')
s=s.replace('    adrp x20, child_status@PAGE', """    /* Session-leader exit revokes the controlling terminal's old files.
     * Reopen the console before the persistent parent reports/reaps. */
    adrp x0, console@PAGE
    add x0, x0, console@PAGEOFF
    mov x1, #2
    movk x1, #2, lsl #16
    mov x2, #0
    mov x16, #5
    svc #0x80
    b.cs failure
    mov x19, x0
    mov x1, #0
    mov x16, #90
    svc #0x80
    b.cs failure
    mov x0, x19
    mov x1, #1
    mov x16, #90
    svc #0x80
    b.cs failure
    mov x0, x19
    mov x1, #2
    mov x16, #90
    svc #0x80
    b.cs failure
    adrp x20, child_status@PAGE""")
s=s.replace('apple_child:\n','''apple_child:
    mov x16, #147
    svc #0x80
    b.cs failure
    mov x0, #0
    mov x1, #0x7461
    movk x1, #0x2000, lsl #16
    mov x2, #0
    mov x16, #54
    svc #0x80
    b.cs failure
''')
s=s.replace('    mov x2, #0\n    mov x16, #59','    adrp x2, apple_env@PAGE\n    add x2, x2, apple_env@PAGEOFF\n    mov x16, #59')
s=s.replace('apple_mode: .asciz "-c"','apple_mode: .asciz "-i"').replace('apple_argv: .quad apple_path,apple_mode,apple_arg,0','apple_argv: .quad apple_path,apple_mode,0')
s+='\n.section __TEXT,__const\nprompt_env: .asciz "PS1=RAVYN-PROMPT> "\nterm_env: .asciz "TERM=dumb"\npath_env: .asciz "PATH=/bin:/usr/bin:/sbin:/usr/sbin"\n.data\n.p2align 3\napple_env: .quad prompt_env,term_env,path_env,0\n';(out/'init.S').write_text(s)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-c',str(out/'init.S'),'-o',str(out/'init.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(out/'init'),str(out/'init.o')],env=e,check=True)
img=a/'images/bigsur-interactive-02.hfs';assert not img.exists();shutil.copyfile(a/'images/bigsur-shell-01.hfs',img);tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
subprocess.run([tool,str(img),'rm','/sbin/launchd'],check=True);subprocess.run([tool,str(img),'add',str(out/'init'),'/sbin/launchd'],check=True);subprocess.run([tool,str(img),'chmod','755','/sbin/launchd'],check=True)