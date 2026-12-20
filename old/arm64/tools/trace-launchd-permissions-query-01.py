#!/usr/bin/env python3
"""Owned cold QEMU/GDB trace for task-access and launchctl print boundaries."""
from pathlib import Path
import json, hashlib, socket, subprocess, time, select
r=Path('/mnt/build/ravynOS/arm64'); p=r/'images/arm-launchd-permissions-02'; base=r/'logs/arm-launchd-permissions-query-gdb-01'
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
hbreak *0xfffffff007592870 if $w1 == 2
commands
silent
printf "QUERY proc=%lx arg=%lx\\n", $x0, $x2
x/13gx $x2
printf "op="
x/s *(unsigned long*)($x2+16)
continue
end
hbreak *0xfffffff0075929c0
commands
silent
printf "QUERY-RETURN errno=%d\\n", $w0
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
                command='/bin/ravyn-permissions-probe; echo RAVYN-PRINT1=$?\n'
                us.sendall(command.encode()); sent.append(command); stage=1
            elif stage==1 and '\nRAVYN-PRINT1=' in txt and txt.count('RAVYN-PROMPT> ')>=2:
                command='echo RAVYN-PRINT2=0\n'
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
