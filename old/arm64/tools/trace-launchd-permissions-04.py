#!/usr/bin/env python3
"""Owned cold QEMU/GDB trace for task-access and launchctl print boundaries."""
from pathlib import Path
import json, hashlib, socket, subprocess, time, select
r=Path('/mnt/build/ravynOS/arm64'); p=r/'images/arm-launchd-permissions-gdb-01'; base=r/'logs/arm-launchd-permissions-gdb-04'
assert not Path(str(base)+'.txt').exists()
m=json.loads((p/'inputs.json').read_text()); uart=Path(str(base)+'.uart.sock')
with socket.socket() as s:
    s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
cmd=[str(r/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot','-S','-gdb',f'tcp:127.0.0.1:{port}']
for n,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(p/n)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
gdbcode=f'''set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:{port}
set $registered = 0
set $printing = 0
hbreak *0x10000ff44 if $registered == 0
commands
silent
printf "ROOTLESS-FD return=%d file=", $w0
x/s *(char**)($x20+0x38)
continue
end
hbreak *0x100008028 if $registered == 0
commands
silent
printf "SERVICE-CREATE flags=%lx label=", $x6
x/s $x2
continue
end
hbreak *0x10002dafc if $registered == 0
commands
silent
printf "TASKACCESS-TRUST predicate=%d taskport=", $w0
x/wx $x19+0x48
continue
end
hbreak *0x10002dd08 if $x3 == 9
commands
silent
printf "TASKACCESS-CLAIM type=%ld domain=%lx port=%lx\\n", $x3, $x0, $x2
continue
end
hbreak *0xfffffff00716f010 if $w1 == 9
commands
silent
set $port9_task = $x0
set $port9_value = $x2
printf "KERNEL-SET-PORT9 task=%lx port=%lx\\n", $x0, $x2
continue
end
hbreak *0xfffffff00716f0bc if $w23 == 9
commands
silent
set $port9_slot = $x8+$x20
printf "KERNEL-STORE-PORT9 slot=%lx old=%lx new=%lx\\n", $port9_slot, *(unsigned long*)$port9_slot, $x21
continue
end
hbreak *0xfffffff00716f0e8 if $w23 == 9
commands
silent
printf "KERNEL-PORT9-RETURN kr=%d slot=%lx stored=%lx expected=%lx\\n", $w0, $port9_slot, *(unsigned long*)$port9_slot, $port9_value
set $registered = 1
continue
end
hbreak *0x1000062a0 if $registered == 1
commands
silent
set $printing = 1
printf "LAUNCHCTL-PRINT enter\\n"
continue
end
hbreak *0x10000d5a0 if $printing == 1 && ($w25 == 2 || $w25 == 3)
commands
silent
printf "LAUNCHCTL-TRANSPORT-RETURN err=%d routine=%d subsystem=%d reply=", $w0, $w24, $w25
x/gx $sp+8
continue
end
hbreak *0x10000d5b8 if $printing == 1 && ($w25 == 2 || $w25 == 3)
commands
silent
printf "LAUNCHCTL-REPLY-ERROR err=%d routine=%d subsystem=%d\\n", $w0, $w24, $w25
continue
end
hbreak *0x10001add0 if $printing == 1
commands
silent
printf "LAUNCHD-JOB-PRINT fd handler reached\\n"
continue
end
hbreak *0x10001adf8 if $printing == 1
commands
silent
printf "LAUNCHD-JOB-FDOPEN result=%lx\\n", $x0
continue
end
hbreak *0x100028678 if $printing == 1
commands
silent
printf "LAUNCHD-DOMAIN-PRINT fd=%ld\\n", $x0
continue
end
hbreak *0x10002867c if $printing == 1
commands
silent
printf "LAUNCHD-DOMAIN-FDOPEN result=%lx\\n", $x0
continue
end
hbreak *0x100025304 if $printing == 1
commands
silent
printf "LAUNCHD-POLICY-ERROR err=%d op=", $w2
x/s $x3
continue
end
hbreak *0x10001b840 if $printing == 1
commands
silent
printf "LAUNCHD-JOB-ERROR err=%d\\n", $w22
continue
end
hbreak *0x100029e70 if $printing == 1
commands
silent
printf "LAUNCHD-DOMAIN-ERROR err=%d\\n", $w23
continue
end
hbreak *0x1000282a4 if $printing == 1
commands
silent
printf "DOMAIN-AUTH-CALL target=%lx operation=%d domain=%lx data=%lx audit=%lx\\n", $x8, $w1, $x0, $x3, $x4
x/8wx $x4
continue
end
hbreak *0x100025300 if $printing == 1 && $w1 == 4
commands
silent
printf "COMMON-AUTH-TAIL target=%lx operation=%d audit=%lx\\n", $x7, $w1, $x4
x/8wx $x4
continue
end
hbreak *0x10001aa2c if $printing == 1
commands
silent
printf "JOB-AUTH-RETURN error=%d\\n", $w0
continue
end
hbreak *0x1000282a8 if $printing == 1
commands
silent
printf "DOMAIN-AUTH-RETURN error=%d\\n", $w0
continue
end
hbreak *0x10000d564 if $printing == 1 && $x1 < 32
commands
silent
printf "ENTITLEMENT-CHECK bit=%d audit=%lx\\n", $w1, $x0
continue
end
hbreak *0x10000d6ec if $printing == 1
commands
silent
printf "ENTITLEMENT-RETURN result=%d bit=%d\\n", $w0, $w19
continue
end
hbreak *0x100013790 if $printing == 1
commands
silent
printf "SANDBOX-CHECK audit=%lx filter=%x operation=", $x0, $w2
x/s $x1
continue
end
hbreak *0x100013794 if $printing == 1
commands
silent
printf "SANDBOX-API-RETURN result=%d\\n", $w0
continue
end
hbreak *0xfffffff007592870 if $printing == 1 && $w1 == 2
commands
silent
printf "SANDBOX-PROVIDER-QUERY proc=%lx selector=%d request=%lx\\n", $x0, $w1, $x2
x/13gx $x2
printf "operation="
x/s *(unsigned long*)($x2+16)
continue
end
hbreak *0xfffffff007592910 if $printing == 1
commands
silent
printf "SANDBOX-PROVIDER-RETURN errno=%d\\n", $w0
continue
end
continue
'''
Path(str(base)+'.gdb').write_text(gdbcode)
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); us=None; dbg=None; started=time.monotonic(); data=bytearray(); sent=[]
try:
    us=socket.socket(socket.AF_UNIX)
    for i in range(100):
        try: us.connect(str(uart)); break
        except (FileNotFoundError,ConnectionRefusedError): time.sleep(.03)
    us.setblocking(False)
    with Path(str(base)+'.txt').open('xb') as glog, Path(str(base)+'-serial.raw').open('xb') as serial:
        dbg=subprocess.Popen(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(base)+'.gdb'],stdout=glog,stderr=subprocess.STDOUT)
        stage=0
        while time.monotonic()-started<45:
            if child.poll() is not None: break
            if select.select([us],[],[],.02)[0]:
                chunk=us.recv(65536)
                if not chunk: break
                data.extend(chunk); serial.write(chunk); serial.flush()
            txt=data.decode(errors='replace').replace('\r','')
            if stage==0 and 'RAVYN-PROMPT> ' in txt:
                command='/bin/launchctl print system/org.ravyn.arm64-probe; echo RAVYN-PRINT1=$?\n'
                us.sendall(command.encode()); sent.append(command); stage=1
            elif stage==1 and '\nRAVYN-PRINT1=' in txt and txt.count('RAVYN-PROMPT> ')>=2:
                command='/bin/launchctl print system; echo RAVYN-PRINT2=$?\n'
                us.sendall(command.encode()); sent.append(command); stage=2
            elif stage==2 and '\nRAVYN-PRINT2=' in txt and txt.count('RAVYN-PROMPT> ')>=3:
                command='/bin/launchctl print system/org.ravyn.arm64-probe >/tmp/ravyn-print.txt; echo RAVYN-PRINT3=$?; /bin/cat /tmp/ravyn-print.txt; echo RAVYN-TRACE-DONE\n'
                us.sendall(command.encode()); sent.append(command); stage=3
            elif stage==3 and '\nRAVYN-TRACE-DONE\n' in txt:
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
