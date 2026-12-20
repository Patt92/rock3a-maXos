#!/usr/bin/env python3
"""Cold-boot Apple launchd, exercise its Bash console and inspect launchctl domain access."""
from pathlib import Path
import argparse, hashlib, json, re, select, socket, subprocess, time
r=Path(__file__).resolve().parents[2]
a=r/'arm64'
p=argparse.ArgumentParser()
p.add_argument('--name',required=True)
p.add_argument('--profile',required=True)
p.add_argument('--seconds',type=float,default=65)
args=p.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_-]+',args.name)
profile=Path(args.profile); m=json.loads((profile/'inputs.json').read_text())
assert m['machine']=='ravyn-pi5-core' and m['cpu_override']=='neoverse-v1' and m['arm64e_optin']
assert m['kernel_sha256']=='a873dec78e8bd50f01a5692fa29ab3b3b717b588efb46d3b0075d15779895d4b'
logs=a/'logs'; report=logs/(args.name+'.json')
assert not report.exists()
qmp=logs/(args.name+'.qmp.sock'); uart=logs/(args.name+'.uart.sock')
assert not qmp.exists() and not uart.exists()
cmd=[str(a/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-qmp','unix:'+str(qmp)+',server=on,wait=off','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot']
for name,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(profile/name)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
started=time.monotonic(); us=qs=None; transcript=bytearray(); sent=[]; events=[]; stage=0
interactive_success=False; complete=False; registers=''; error=None
try:
    def connect(path):
        sock=socket.socket(socket.AF_UNIX); sock.settimeout(.1)
        while time.monotonic()-started<15:
            try: sock.connect(str(path)); sock.settimeout(5); return sock
            except (FileNotFoundError,ConnectionRefusedError):
                if child.poll() is not None: raise RuntimeError('QEMU exited before socket readiness')
                time.sleep(.01)
        raise TimeoutError(str(path))
    us=connect(uart); qs=connect(qmp); qf=qs.makefile('rwb',buffering=0); json.loads(qf.readline())
    def qexecute(command,arguments=None):
        request={'execute':command}
        if arguments: request['arguments']=arguments
        qf.write(json.dumps(request).encode()+b'\n')
        while True:
            row=json.loads(qf.readline())
            if 'event' in row: events.append(row); continue
            if 'error' in row: raise RuntimeError(row)
            return row['return']
    qexecute('qmp_capabilities'); us.setblocking(False)
    def send(command):
        us.sendall(command.encode()); sent.append({'elapsed':time.monotonic()-started,'text':command}); print('Sent interactive stage',len(sent),flush=True)
    raw=logs/(args.name+'-serial.raw')
    with raw.open('xb') as capture:
        while time.monotonic()-started<args.seconds:
            if child.poll() is not None: break
            if select.select([us],[],[],.05)[0]:
                chunk=us.recv(65536)
                if not chunk: break
                transcript.extend(chunk); capture.write(chunk); capture.flush()
            text=transcript.decode(errors='replace').replace('\r','')
            if stage==0 and 'RAVYN-PROMPT> ' in text:
                send('echo RAVYN-INTERACTIVE-ONE=$((9*7)); /bin/echo RAVYN-APPLE-ECHO-OK; /bin/ls /bin\n'); stage=1
            elif stage==1 and re.search(r'^RAVYN-INTERACTIVE-ONE=63$',text,re.M) and re.search(r'^RAVYN-APPLE-ECHO-OK$',text,re.M) and text.count('RAVYN-PROMPT> ')>=2:
                interactive_success=True
                send('/bin/launchctl print system/org.ravyn.arm64-probe; echo RAVYN-LAUNCHCTL-DONE\n'); stage=2
            elif stage==2 and re.search(r'^RAVYN-LAUNCHCTL-DONE$',text,re.M) and text.count('RAVYN-PROMPT> ')>=3:
                send('echo RAVYN-INTERACTIVE-COMPLETE; exit 0\n'); stage=3
            elif stage==3 and re.search(r'^RAVYN-INTERACTIVE-COMPLETE$',text,re.M):
                complete=True; time.sleep(.5); break
            if 'panic(' in text: break
    try:
        qexecute('stop'); registers=qexecute('human-monitor-command',{'command-line':'info registers'}); qexecute('quit')
    except Exception as exc: error='QMP shutdown: '+repr(exc)
except Exception as exc: error=repr(exc)
finally:
    for sock in [us,qs]:
        if sock:
            try: sock.close()
            except Exception: pass
    if child.poll() is None:
        child.terminate()
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired: child.kill()
    stdout,stderr=child.communicate(timeout=5); (logs/(args.name+'-host.txt')).write_bytes(stdout+stderr)
text=transcript.decode(errors='replace').replace('\r','')
probe=re.search(r'RAVYN-LAUNCHD-JOB pid=(\d+) ppid=(\d+) value=(\d+)',text)
eperm=re.search(r'Could not print domain:\s*(\d+): ([^\n]+)',text)
launchctl_status='EPERM' if eperm and eperm.group(1)=='1' else ('PRINTED' if 'system/org.ravyn.arm64-probe' in text and 'Could not print domain' not in text else 'OTHER/UNRESOLVED')
passed=complete and interactive_success and probe and probe.group(2)=='1'
data={
 'status':'PASS launchd-managed Apple interactive Bash' if passed else 'FAIL/INCOMPLETE launchd-managed Apple interactive Bash',
 'profile':str(profile),'inputs':m,'command':cmd,'qemu_pid':child.pid,'qemu_exit':child.returncode,'elapsed_seconds':time.monotonic()-started,
 'sent':sent,'last_stage':stage,'error':error,'events':events,
 'launchd_probe':{'pid':int(probe.group(1)),'ppid':int(probe.group(2)),'value':int(probe.group(3))} if probe else None,
 'interactive_success':interactive_success,'completion_marker':complete,'launchctl_status':launchctl_status,
 'launchctl_error':{'code':eperm.group(1),'message':eperm.group(2)} if eperm else None,
 'serial':text,'registers':registers,'raw_sha256':hashlib.sha256((logs/(args.name+'-serial.raw')).read_bytes()).hexdigest()
}
report.write_text(json.dumps(data,indent=2)+'\n')
print(data['status'],'launchctl='+launchctl_status); print(text[-5000:])
raise SystemExit(0 if passed else 1)
