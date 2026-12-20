#!/usr/bin/env python3
"""Exercise Apple launchd, xpcproxy, taskgated, task_for_pid/sample and XPC environment."""
from pathlib import Path
import argparse,hashlib,json,re,select,socket,subprocess,time
r=Path(__file__).resolve().parents[2]; a=r/'arm64'
p=argparse.ArgumentParser(); p.add_argument('--name',required=True); p.add_argument('--profile',required=True); p.add_argument('--seconds',type=float,default=65); args=p.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_-]+',args.name)
profile=Path(args.profile); m=json.loads((profile/'inputs.json').read_text())
assert m['machine']=='ravyn-pi5-core' and m['cpu_override']=='neoverse-v1' and m['arm64e_optin']
assert hashlib.sha256((profile/'kernel.arm64.macho').read_bytes()).hexdigest()==m['kernel_sha256']
logs=a/'logs'; report=logs/(args.name+'.json'); assert not report.exists()
qmp=logs/(args.name+'.qmp.sock'); uart=logs/(args.name+'.uart.sock'); assert not qmp.exists() and not uart.exists()
cmd=[str(a/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-qmp','unix:'+str(qmp)+',server=on,wait=off','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot']
for name,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(profile/name)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); started=time.monotonic()
us=qs=None; transcript=bytearray(); sent=[]; stage=0; error=None; complete=False; interactive=False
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
    while True:
        row=json.loads(qf.readline())
        if 'return' in row: break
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
            prompts=text.count('RAVYN-PROMPT> ')
            if stage==0 and prompts>=1:
                send('echo RAVYN-INTERACTIVE-ONE=$((9*7)); /bin/echo RAVYN-APPLE-ECHO-OK; /bin/ls /bin\n'); stage=1
            elif stage==1 and re.search(r'^RAVYN-INTERACTIVE-ONE=63$',text,re.M) and re.search(r'^RAVYN-APPLE-ECHO-OK$',text,re.M) and prompts>=2:
                interactive=True; send('/bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-PS-DONE\n'); stage=2
            elif stage==2 and re.search(r'^RAVYN-PS-DONE$',text,re.M) and prompts>=3:
                send('/usr/bin/sample 1 1 10 -mayDie -file /tmp/ravyn-taskaccess; echo RAVYN-SAMPLE-STATUS=$?; echo RAVYN-SAMPLE-DONE\n'); stage=3
            elif stage==3 and re.search(r'^RAVYN-SAMPLE-DONE$',text,re.M) and prompts>=4:
                send('/bin/launchctl bootout system/org.ravyn.arm64-kickstart; echo RAVYN-BOOTOUT-STATUS=$?; /bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; echo RAVYN-BOOTSTRAP-STATUS=$?; /bin/launchctl kickstart system/org.ravyn.arm64-kickstart; echo RAVYN-KICKSTART-STATUS=$?; /bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-KICKSTART-PS-DONE; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-LAUNCHCTL-DONE; /bin/launchctl kill SIGTERM system/org.ravyn.arm64-kickstart; echo RAVYN-KILL-STATUS=$?; /bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-KILL-PS-DONE\n'); stage=4
            elif stage==4 and re.search(r'^RAVYN-LAUNCHCTL-DONE$',text,re.M) and prompts>=5:
                send('echo RAVYN-XPC-NULL=$XPC_NULL_BOOTSTRAP RAVYN-XPC-UNAVAILABLE=$XPC_SERVICES_UNAVAILABLE FLAGS=$XPC_FLAGS; echo RAVYN-XPC-DONE\n'); stage=5
            elif stage==5 and re.search(r'^RAVYN-XPC-DONE$',text,re.M) and prompts>=6:
                send('echo RAVYN-INTERACTIVE-COMPLETE; exit 0\n'); stage=6
            elif stage==6 and re.search(r'^RAVYN-INTERACTIVE-COMPLETE$',text,re.M):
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
launchctl='EPERM' if eperm and eperm.group(1)=='1' else ('PRINTED' if 'system/org.ravyn.arm64-probe' in text and not eperm else 'OTHER/UNRESOLVED')
ps_done=list(re.finditer(r'^RAVYN-PS-DONE$',text,re.M)); ps_start=text.find('PID  PPID'); ps_block=text[ps_start:ps_done[0].start()] if ps_start>=0 and ps_done else ''
taskgated='/usr/libexec/taskgated' in ps_block
sample_status=re.search(r'^RAVYN-SAMPLE-STATUS=(\d+)$',text,re.M)
bootout_status=re.search(r'^RAVYN-BOOTOUT-STATUS=(\d+)$',text,re.M)
bootstrap_status=re.search(r'^RAVYN-BOOTSTRAP-STATUS=(\d+)$',text,re.M)
kickstart_status=re.search(r'^RAVYN-KICKSTART-STATUS=(\d+)$',text,re.M)
kickstart_process_visible=bool(re.search(r'^\s*\d+\s+\d+\s+\d+\s+/bin/sleep\s*$',text,re.M))
kill_status=re.search(r'^RAVYN-KILL-STATUS=(\d+)$',text,re.M)
kill_marker=kill_status.end() if kill_status else -1
kill_ps_start=text.find('PID  PPID',kill_marker)
kill_ps_end=text.find('RAVYN-KILL-PS-DONE',kill_ps_start)
kill_ps_block=text[kill_ps_start:kill_ps_end] if kill_ps_start>=0 and kill_ps_end>kill_ps_start else ''
kickstart_process_visible_after_kill='/bin/sleep' in kill_ps_block
service_lifecycle_passed=bool(bootout_status and bootout_status.group(1)=='0' and bootstrap_status and bootstrap_status.group(1)=='0' and kickstart_status and kickstart_status.group(1)=='0' and kickstart_process_visible and kill_status and kill_status.group(1)=='0' and not kickstart_process_visible_after_kill)
xpc=re.search(r'^RAVYN-XPC-NULL=(\S*) RAVYN-XPC-UNAVAILABLE=(\S*) FLAGS=(.*)$',text,re.M)
passed=complete and interactive and probe and probe.group(2)=='1' and taskgated and sample_status and sample_status.group(1)=='0'
data={'status':(('PASS launchd/taskgated shell and sample smoke; service-lifecycle='+('PASS' if service_lifecycle_passed else 'not-verified')+'; launchctl print='+launchctl) if passed else 'FAIL/INCOMPLETE launchd/taskgated shell and sample smoke'),
'profile':str(profile),'inputs':m,'qemu_command':cmd,'qemu_pid':child.pid,'qemu_exit':child.returncode,'elapsed_seconds':time.monotonic()-started,
'sent':sent,'stage':stage,'error':error,'launchd_probe':{'pid':int(probe.group(1)),'ppid':int(probe.group(2)),'value':int(probe.group(3))} if probe else None,
'interactive_success':interactive,'completion_marker':complete,'taskgated_visible_in_ps':taskgated,'ps_output':ps_block,
'sample_exit_status':int(sample_status.group(1)) if sample_status else None,'bootout_status':int(bootout_status.group(1)) if bootout_status else None,'bootstrap_status':int(bootstrap_status.group(1)) if bootstrap_status else None,'kickstart_status':int(kickstart_status.group(1)) if kickstart_status else None,'kickstart_process_visible':kickstart_process_visible,'kill_status':int(kill_status.group(1)) if kill_status else None,'kickstart_process_visible_after_kill':kickstart_process_visible_after_kill,'service_lifecycle_passed':service_lifecycle_passed,'launchctl_status':launchctl,
'launchctl_error':{'code':eperm.group(1),'message':eperm.group(2)} if eperm else None,
'xpc_environment':{'XPC_NULL_BOOTSTRAP':xpc.group(1),'XPC_SERVICES_UNAVAILABLE':xpc.group(2),'XPC_FLAGS':xpc.group(3)} if xpc else None,
'serial':text,'raw_sha256':hashlib.sha256((logs/(args.name+'-serial.raw')).read_bytes()).hexdigest()}
report.write_text(json.dumps(data,indent=2)+'\n')
print(data['status'],'taskgated='+str(taskgated),'sample_exit='+str(data['sample_exit_status']),'bootout='+str(data['bootout_status']),'bootstrap='+str(data['bootstrap_status']),'kickstart='+str(data['kickstart_status']),'sleep_visible='+str(kickstart_process_visible),'kill='+str(data['kill_status']),'sleep_after_kill='+str(kickstart_process_visible_after_kill),'lifecycle='+str(service_lifecycle_passed),'launchctl='+launchctl,'xpc='+str(data['xpc_environment']))
print(text[-6500:])
raise SystemExit(0 if passed else 1)
