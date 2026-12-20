from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS/arm64');p=r/'tools/init-probe.S';s=p.read_text();needle='    mov x0, #1\n    adrp x1, message@PAGE';assert s.count(needle)==1
s=s.replace(needle,'''    /* Exercise copyin's fault recovery against an unmapped user page. */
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
    mov x16, #116
    svc #0x80
    b.cs failure
'''+needle)
s=s.replace('open/dup2/write passed', 'open/dup2/write/gettimeofday/EFAULT passed')
s=s.replace('    mov x2, #77', '    mov x2, #'+str(len('RAVYN ARM USERSPACE: static ARM64 init running; getpid=1; open/dup2/write/gettimeofday/EFAULT passed\n')))
s=s.replace('    svc #0x80\n    b loop', '''    svc #0x80
    b.cs failure
    mov x16, #20
    svc #0x80
    cmp x0, #1
    b.ne failure
    mov x0, #1
    adrp x1, heartbeat@PAGE
    add x1, x1, heartbeat@PAGEOFF
    mov x2, #25
    mov x16, #4
    svc #0x80
    b.cs failure
    b loop''')
s=s.replace('message_end:\n.data','message_end:\nheartbeat: .ascii "RAVYN ARM USERSPACE: tick\\n"\n.data')
s += '\nnow: .quad 0,0\n'
p.write_text(s)
p=r/'tools/build-init-root.py';s=p.read_text().replace("message='RAVYN ARM USERSPACE: static ARM64 init running; getpid=1; open/dup2/write passed\\n';s=s.replace('#(message_end-message)','#'+str(len(message)));p.write_text(s)","p.write_text(s)")
s=s.replace("assert not img.exists();shutil.copy2", "img=a/'images/init-checked-root.hfs';assert not img.exists();shutil.copy2")
p.write_text(s)