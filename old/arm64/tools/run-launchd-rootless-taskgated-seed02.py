#!/usr/bin/env python3
"""Cold-boot Apple launchd with taskgated RunAtLoad and inspect its process/domain state."""
from pathlib import Path
import argparse,hashlib,json,re,select,socket,subprocess,time
r=Path(__file__).resolve().parents[2]; a=r/'arm64'
p=argparse.ArgumentParser(); p.add_argument('--name',required=True); p.add_argument('--profile',required=True); p.add_argument('--seconds',type=float,default=65); args=p.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_-]+',args.name)
profile=Path(args.profile); m=json.loads((profile/'inputs.json').read_text())
assert m['machine']=='ravyn-pi5-core' and m['cpu_override']=='neoverse-v1' and m['arm64e_optin']
assert m['kernel_sha256']=='c46a3bcb0081a28c30ce18412e7d469b7db7a740b6579c2bd74214d65b88c903'
logs=a/'logs'; report=logs/(args.name+'.json'); assert not report.exists()
qmp=logs/(args.name+'.qmp.sock'); uart=logs/(args.name+'.uart.sock'); assert not qmp.exists() and not uart.exists()
cmd=[str(a/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-qmp','unix:'+str(qmp)+',server=on,wait=off','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot']
for name,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(profile/name)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); started=time.monotonic()
us=qs=None; transcript=bytearray(); sent=[]; stage=0; error=None; complete=False; initial_shell=False
try:
    def connect(path):
        s=socket.socket(socket.AF_UNIX); s.settimeout(.1)
        while time.monotonic()-started<15:
            try: s.connect(str(path)); s.settimeout(5); return s
            except (FileNotFoundError,ConnectionRefusedError):
                if child.poll() is not None: raise RuntimeError('QEMU exited before socket readiness')
                time.sleep(.01)
        raise TimeoutError(str(path))
    us=connect(uart); qs=connect(qmp); qf=qs.makefile('rwb',buffering=0); json.loads(qf.readline())
    qf.write(json.dumps({'execute':'qmp_capabilities'}).encode()+b'\n')
    while 'return' not in json.loads(qf.readline()): pass
    us.setblocking(False)
    def send(s): us.sendall(s.encode()); sent.append({'elapsed':time.monotonic()-started,'text':s}); print('Sent stage',len(sent),flush=True)
    raw=logs/(args.name+'-serial.raw')
    with raw.open('xb') as cap:
        while time.monotonic()-started<args.seconds:
            if child.poll() is not None: break
            if select.select([us],[],[],.05)[0]:
                chunk=us.recv(65536)
                if not chunk: break
                transcript.extend(chunk); cap.write(chunk); cap.flush()
            text=transcript.decode(errors='replace').replace('\r','')
            if stage==0 and 'RAVYN-PROMPT> ' in text:
                send('echo RAVYN-INTERACTIVE-ONE=$((9*7)); /bin/echo RAVYN-APPLE-ECHO-OK; /bin/ls /bin\n'); stage=1
            elif stage==1 and re.search(r'^RAVYN-INTERACTIVE-ONE=63$',text,re.M) and re.search(r'^RAVYN-APPLE-ECHO-OK$',text,re.M) and text.count('RAVYN-PROMPT> ')>=2:
                initial_shell=True; send('/bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-PS-DONE\n'); stage=2
            elif stage==2 and re.search(r'^RAVYN-PS-DONE$',text,re.M) and text.count('RAVYN-PROMPT> ')>=3:
                send('/bin/launchctl print system/org.ravyn.arm64-probe; echo RAVYN-LAUNCHCTL-DONE\n'); stage=3
            elif stage==3 and re.search(r'^RAVYN-LAUNCHCTL-DONE$',text,re.M) and text.count('RAVYN-PROMPT> ')>=4:
                send('echo RAVYN-INTERACTIVE-COMPLETE; exit 0\n'); stage=4
            elif stage==4 and re.search(r'^RAVYN-INTERACTIVE-COMPLETE$',text,re.M):
                complete=True; time.sleep(.5); break
            if 'panic(' in text: break
except Exception as exc: error=repr(exc)
finally:
    for s in (us,qs):
        if s:
            try: s.close()
            except Exception: pass
    if child.poll() is None:
        child.terminate()
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired: child.kill()
    out,err=child.communicate(timeout=5); (logs/(args.name+'-host.txt')).write_bytes(out+err)
text=transcript.decode(errors='replace').replace('\r','')
probe=re.search(r'RAVYN-LAUNCHD-JOB pid=(\d+) ppid=(\d+) value=(\d+)',text)
eperm=re.search(r'Could not print domain:\s*(\d+): ([^\n]+)',text)
status='EPERM' if eperm and eperm.group(1)=='1' else ('PRINTED' if 'system/org.ravyn.arm64-probe' in text and not eperm else 'OTHER/UNRESOLVED')
ps_start=text.find('/bin/ps -A -o pid,ppid,uid,comm')
ps_command_end=text.find('\n',ps_start)
ps_end=text.find('RAVYN-PS-DONE',ps_command_end)
ps_block=text[ps_command_end:ps_end] if ps_start>=0 and ps_command_end>ps_start and ps_end>ps_command_end else ''
taskgated=bool(re.search(r'/usr/libexec/taskgated(?:\s|$)',ps_block,re.M))
passed=complete and initial_shell and probe and probe.group(2)=='1' and 'RAVYN-PS-DONE' in text
data={'status':'PASS taskgated RunAtLoad interactive boot' if passed else 'FAIL/INCOMPLETE taskgated RunAtLoad interactive boot',
 'profile':str(profile),'inputs':m,'qemu_command':cmd,'qemu_pid':child.pid,'qemu_exit':child.returncode,'elapsed_seconds':time.monotonic()-started,
 'sent':sent,'stage':stage,'error':error,'launchd_probe':{'pid':int(probe.group(1)),'ppid':int(probe.group(2)),'value':int(probe.group(3))} if probe else None,
 'interactive_success':initial_shell,'completion_marker':complete,'taskgated_visible_in_ps':taskgated,
 'ps_output':ps_block,'launchctl_status':status,'launchctl_error':{'code':eperm.group(1),'message':eperm.group(2)} if eperm else None,
 'serial':text,'raw_sha256':hashlib.sha256((logs/(args.name+'-serial.raw')).read_bytes()).hexdigest()}
report.write_text(json.dumps(data,indent=2)+'\n')
print(data['status'],'taskgated_visible_in_ps='+str(taskgated),'launchctl='+status); print(text[-5000:])
raise SystemExit(0 if passed else 1)
