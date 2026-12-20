#!/usr/bin/env python3
"""Reproduce manual launchd bootout/bootstrap on the accepted cold profile."""
from pathlib import Path
import argparse,hashlib,json,re,select,socket,subprocess,time
r=Path(__file__).resolve().parents[2]; a=r/'arm64'
p=argparse.ArgumentParser(); p.add_argument('--name',required=True); p.add_argument('--profile',required=True); p.add_argument('--seconds',type=float,default=65); args=p.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_-]+',args.name)
profile=Path(args.profile); m=json.loads((profile/'inputs.json').read_text())
assert m['machine']=='ravyn-pi5-core' and m['cpu_override']=='neoverse-v1' and m['arm64e_optin']
assert m['kernel_sha256']=='b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9'
assert hashlib.sha256((profile/'kernel.arm64.macho').read_bytes()).hexdigest()==m['kernel_sha256']
logs=a/'logs'; report=logs/(args.name+'.json'); assert not report.exists()
qmp=logs/(args.name+'.qmp.sock'); uart=logs/(args.name+'.uart.sock'); assert not qmp.exists() and not uart.exists()
cmd=[str(a/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-qmp','unix:'+str(qmp)+',server=on,wait=off','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot']
for name,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(profile/name)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); started=time.monotonic()
us=qs=None; transcript=bytearray(); sent=[]; stage=0; error=None; complete=False; initial_shell=False
raw=logs/(args.name+'-serial.raw'); raw.touch(exist_ok=False)
try:
    def connect(path):
        s=socket.socket(socket.AF_UNIX); s.settimeout(.1)
        while time.monotonic()-started<15:
            try: s.connect(str(path)); s.settimeout(25); return s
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
    with raw.open('ab') as cap:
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
                send('/bin/launchctl print system/org.ravyn.arm64-probe; echo RAVYN-PRINT-JOB-STATUS=$?; /bin/launchctl print system; echo RAVYN-PRINT-SYSTEM-STATUS=$?; /bin/ravyn-permissions-probe; echo RAVYN-PERMISSIONS-PROBE-STATUS=$?; /bin/launchctl kickstart system/org.ravyn.arm64-kickstart; echo RAVYN-KICKSTART-STATUS=$?; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-RUNNING-STATUS=$?; /bin/launchctl kill SIGTERM system/org.ravyn.arm64-kickstart; echo RAVYN-KILL-STATUS=$?; /bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-LIFECYCLE-DONE; /bin/ls -l /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; /bin/cat /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; echo RAVYN-PLIST-DONE; /bin/launchctl bootout system/org.ravyn.arm64-kickstart; echo RAVYN-BOOTOUT-STATUS=$?; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-BOOTOUT-STATUS=$?; /bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; echo RAVYN-BOOTSTRAP-STATUS=$?; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-BOOTSTRAP-STATUS=$?; /bin/launchctl kickstart system/org.ravyn.arm64-kickstart; echo RAVYN-KICKSTART-BOOTSTRAP-STATUS=$?; /bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-BOOTSTRAP-PS-DONE; /bin/sleep 2; /bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; echo RAVYN-BOOTSTRAP-RETRY-STATUS=$?; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-RETRY-STATUS=$?; /bin/launchctl kill SIGTERM system/org.ravyn.arm64-kickstart; echo RAVYN-KILL-RETRY-STATUS=$?; echo RAVYN-LAUNCHCTL-DONE\n'); stage=3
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
keys=['PRINT-JOB-STATUS','PRINT-SYSTEM-STATUS','PERMISSIONS-PROBE-STATUS','PRINT-RUNNING-STATUS','KICKSTART-STATUS','KILL-STATUS','PERMISSIONS-CHECKS','PERMISSIONS-FAILURES','PERMISSIONS-NONROOT-DENIED','BOOTOUT-STATUS','PRINT-BOOTOUT-STATUS','BOOTSTRAP-STATUS','PRINT-BOOTSTRAP-STATUS','KICKSTART-BOOTSTRAP-STATUS','BOOTSTRAP-RETRY-STATUS','PRINT-RETRY-STATUS','KILL-RETRY-STATUS']
results={key:[int(n) for n in re.findall(r'^RAVYN-'+re.escape(key)+r'=(\d+)$',text,re.M)] for key in keys}
probe=re.search(r'RAVYN-LAUNCHD-JOB pid=(\d+) ppid=(\d+) value=(\d+)',text)
checks={key:results[key]==[0] for key in ['PRINT-JOB-STATUS','PRINT-SYSTEM-STATUS','PERMISSIONS-PROBE-STATUS','PRINT-RUNNING-STATUS','KICKSTART-STATUS','KILL-STATUS']}
checks['port9_in_system_domain']=bool(re.search(r'task-special ports = \{.*?0x[0-9a-f]+\s+9\s+access\s+com\.apple\.taskgated',text,re.S))
checks['service_removed_after_kill']='\nRAVYN-KILL-STATUS=0\n' in text and not re.search(r'/bin/sleep(?:\s|$)',text.split('\nRAVYN-KILL-STATUS=0\n',1)[-1].split('RAVYN-LIFECYCLE-DONE',1)[0],re.M)
checks['guest_negative_checks']=results['PERMISSIONS-CHECKS']==[10] and results['PERMISSIONS-FAILURES']==[0] and results['PERMISSIONS-NONROOT-DENIED']==[1]
checks['interactive_shell']=bool(initial_shell and complete)
checks['runatload_probe']=bool(probe and probe.group(2)=='1')
reproduced=all(results[key]==[expected] for key,expected in [('BOOTOUT-STATUS',0),('PRINT-BOOTOUT-STATUS',113),('BOOTSTRAP-STATUS',5),('PRINT-BOOTSTRAP-STATUS',113),('KICKSTART-BOOTSTRAP-STATUS',113)])
passed=all(checks.values())
data={'status':('PASS accepted control regression; '+('manual bootstrap EIO reproduced' if reproduced else 'manual bootstrap result captured')) if passed else 'FAIL/INCOMPLETE accepted control regression',
'profile':str(profile),'inputs':m,'checks':checks,'status_records':results,'manual_bootstrap_eio_reproduced':reproduced,'qemu_command':cmd,'qemu_pid':child.pid,'qemu_exit':child.returncode,'elapsed_seconds':time.monotonic()-started,'sent':sent,'stage':stage,'error':error,'serial':text,'raw_sha256':hashlib.sha256((logs/(args.name+'-serial.raw')).read_bytes()).hexdigest()}
report.write_text(json.dumps(data,indent=2)+'\n')
print(data['status']); print(json.dumps({'checks':checks,'status_records':results},indent=2)); print(text[-7500:])
raise SystemExit(0 if passed else 1)
