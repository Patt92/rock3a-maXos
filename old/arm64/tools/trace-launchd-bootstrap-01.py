#!/usr/bin/env python3
"""Owned cold QEMU/GDB trace for task-access and launchctl print boundaries."""
from pathlib import Path
import json, hashlib, socket, subprocess, time, select
r=Path('/mnt/build/ravynOS/arm64'); p=r/'images/arm-launchd-bootstrap-gdb-01'; base=r/'logs/arm-launchd-bootstrap-gdb-01'
assert not Path(str(base)+'.txt').exists()
m=json.loads((p/'inputs.json').read_text()); uart=Path(str(base)+'.uart.sock')
with socket.socket() as s:
    s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
cmd=[str(r/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot','-S','-gdb',f'tcp:127.0.0.1:{port}']
for n,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(p/n)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
gdbcode='set architecture aarch64\nset pagination off\nset confirm off\ntarget remote 127.0.0.1:__PORT__\nset $manual = 0\nhbreak *0x100027d54\ncommands\nsilent\nset $manual = 1\nprintf "BOOTSTRAP-ROUTINE800 domain=%lx request=%lx audit=%lx\\n", $x21, $x20, $x22\nx/8wx $x22\ncontinue\nend\nhbreak *0x100011eb0 if $manual == 1\ncommands\nsilent\nprintf "BOOTSTRAP-IO-ENTER domain=%lx operation=%d reply=%lx paths=%lx flags=%lx audit=%lx\\n", $x0, $w1, $x2, $x3, $x5, $x4\nx/8wx $x4\ncontinue\nend\nhbreak *0x10001200c if $manual == 1\ncommands\nsilent\nprintf "FORBIDDEN-CONTROL-RETURN result=%d\\n", $w0\ncontinue\nend\nhbreak *0x100013790 if $manual == 1\ncommands\nsilent\nprintf "SANDBOX-CHECK flags=%x operation=", $w2\nx/s $x1\ncontinue\nend\nhbreak *0x100013794 if $manual == 1\ncommands\nsilent\nprintf "SANDBOX-RETURN result=%d\\n", $w0\ncontinue\nend\nhbreak *0x1000137e0 if $manual == 1\ncommands\nsilent\nprintf "SANDBOX-CHECK2 flags=%x operation=", $w2\nx/s $x1\ncontinue\nend\nhbreak *0x1000137e4 if $manual == 1\ncommands\nsilent\nprintf "SANDBOX-RETURN2 result=%d\\n", $w0\ncontinue\nend\nhbreak *0x10000fe6c if $manual == 1\ncommands\nsilent\nprintf "PLIST-OPEN path="\nx/s $x0\ncontinue\nend\nhbreak *0x10000fe70 if $manual == 1\ncommands\nsilent\nprintf "PLIST-OPEN-RETURN fd=%d\\n", $w0\ncontinue\nend\nhbreak *0x10000fe80 if $manual == 1\ncommands\nsilent\nprintf "PLIST-FSTAT-RETURN result=%d size=%ld mode=%x\\n", $w0, *(unsigned long*)($x20+0xb8), *(unsigned short*)($x20+0x5c)\ncontinue\nend\nhbreak *0x10000ff44 if $manual == 1\ncommands\nsilent\nprintf "PLIST-ROOTLESS-RETURN result=%d path=", $w0\nx/s *(unsigned long*)($x20+0x38)\ncontinue\nend\nhbreak *0x10000ff78 if $manual == 1\ncommands\nsilent\nprintf "PLIST-READ fd=%d buffer=%lx expected=%ld\\n", $w0, $x1, $x2\ncontinue\nend\nhbreak *0x10000ff7c if $manual == 1\ncommands\nsilent\nprintf "PLIST-READ-RETURN actual=%ld expected=%ld\\n", $x0, $x22\ncontinue\nend\nhbreak *0x100010220 if $manual == 1\ncommands\nsilent\nprintf "PLIST-IO-COMPLETE error=%d data=%lx path=", $w2, $x1\nx/s *(unsigned long*)($x0+0x38)\ncontinue\nend\nhbreak *0x10001350c if $manual == 1\ncommands\nsilent\nprintf "BOOTSTRAP-PATH-ERROR error=%d caller=%lx class=%d path=", $w2, $x30, *(unsigned char*)($x0+0x60)\nx/s $x1\nbt 5\ncontinue\nend\nhbreak *0x1000123d4 if $manual == 1\ncommands\nsilent\nprintf "BOOTSTRAP-REPLY aggregate-error=%d operation=%d class=%d\\n", *(int*)($x22+0x5c), *(unsigned char*)($x22+0x58), *(unsigned char*)($x22+0x60)\ncontinue\nend\nhbreak *0x10000d5a0 if $manual == 1 && $w24 == 800\ncommands\nsilent\nprintf "CLIENT-XPC-TRANSPORT result=%d routine=%d subsystem=%d\\n", $w0, $w24, $w25\ncontinue\nend\nhbreak *0x10000d5b8 if $manual == 1 && $w24 == 800\ncommands\nsilent\nprintf "CLIENT-XPC-REPLY-HEADER error=%d routine=%d subsystem=%d\\n", $w0, $w24, $w25\ncontinue\nend\nhbreak *0x100004c9c if $manual == 1\ncommands\nsilent\nprintf "CLIENT-COMMON-RETURN error=%d\\n", $w0\ncontinue\nend\nhbreak *0x100004cb4 if $manual == 1\ncommands\nsilent\nprintf "CLIENT-BOOTSTRAP-ERROR error=%d\\n", $w0\ncontinue\nend\nhbreak *0xfffffff007592870 if $manual == 1 && $w1 == 2\ncommands\nsilent\nprintf "KERNEL-SANDBOX-QUERY request=%lx\\n", $x2\nx/13gx $x2\nprintf "operation="\nx/s *(unsigned long*)($x2+16)\ncontinue\nend\ncontinue\n'.replace('__PORT__',str(port))
Path(str(base)+'.gdb').write_text(gdbcode)
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); us=None; dbg=None; started=time.monotonic(); data=bytearray(); sent=[]
try:
    us=socket.socket(socket.AF_UNIX)
    for i in range(500):
        try: us.connect(str(uart)); break
        except (FileNotFoundError,ConnectionRefusedError): time.sleep(.03)
    us.setblocking(False)
    with Path(str(base)+'.txt').open('xb') as glog, Path(str(base)+'-serial.raw').open('xb') as serial:
        dbg=subprocess.Popen(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(base)+'.gdb'],stdout=glog,stderr=subprocess.STDOUT)
        stage=0
        while time.monotonic()-started<75:
            if child.poll() is not None: break
            if select.select([us],[],[],.02)[0]:
                chunk=us.recv(65536)
                if not chunk: break
                data.extend(chunk); serial.write(chunk); serial.flush()
            txt=data.decode(errors='replace').replace('\r','')
            if stage==0 and 'RAVYN-PROMPT> ' in txt:
                command='/bin/launchctl bootout system/org.ravyn.arm64-kickstart; echo RAVYN-BOOTOUT-STATUS=$?; /bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; echo RAVYN-BOOTSTRAP-STATUS=$?; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-AFTER-STATUS=$?; echo RAVYN-TRACE-DONE\n'
                us.sendall(command.encode()); sent.append(command); stage=1
            elif stage==1 and '\nRAVYN-TRACE-DONE\n' in txt:
                time.sleep(.1); break
            if 'panic(' in txt: break

finally:
    if dbg and dbg.poll() is None:
        dbg.terminate()
        try: dbg.wait(timeout=2)
        except subprocess.TimeoutExpired: dbg.kill(); dbg.wait()
    if us: us.close()
    if child.poll() is None:
        child.terminate()
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired: child.kill(); child.wait()
    out,err=child.communicate(); Path(str(base)+'-host.txt').write_bytes(out+err)
report={'qemu_pid':child.pid,'qemu_command':cmd,'profile':str(p),'inputs':m,'sent':sent,'elapsed':time.monotonic()-started,'serial_sha256':hashlib.sha256(data).hexdigest(),'serial':data.decode(errors='replace')}
Path(str(base)+'.json').write_text(json.dumps(report,indent=2)+'\n')
print(Path(str(base)+'.txt').read_text()[-17000:]); print(data.decode(errors='replace')[-5000:])
