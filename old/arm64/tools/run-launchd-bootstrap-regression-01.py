#!/usr/bin/env python3
"""Cold regression of manual bootstrap, supervision, and nonroot import refusal."""
from pathlib import Path
import argparse,hashlib,json,re,select,socket,subprocess,time
PROMPT = 'RAVYN-PROMPT> '
GROUP_LINE_BYTES = 320
WRITE_CHUNK_BYTES = 48
WRITE_PAUSE_SECONDS = .01

def bootstrap_operations(include_mutation):
    operations = ['/bin/launchctl print system/org.ravyn.arm64-probe; echo RAVYN-PRINT-JOB-STATUS=$?', '/bin/launchctl print system; echo RAVYN-PRINT-SYSTEM-STATUS=$?', '/bin/ravyn-permissions-probe; echo RAVYN-PERMISSIONS-PROBE-STATUS=$?', '/bin/launchctl kickstart system/org.ravyn.arm64-kickstart; echo RAVYN-KICKSTART-STATUS=$?', '/bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-RUNNING-STATUS=$?', '/bin/launchctl kill SIGTERM system/org.ravyn.arm64-kickstart; echo RAVYN-KILL-STATUS=$?', '/bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-LIFECYCLE-DONE', '/bin/launchctl bootout system/org.ravyn.arm64-kickstart; echo RAVYN-BOOTOUT-STATUS=$?', '/bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-BOOTOUT-STATUS=$?', '/bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist; echo RAVYN-BOOTSTRAP-STATUS=$?', '/bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-BOOTSTRAP-STATUS=$?', '/bin/launchctl kickstart system/org.ravyn.arm64-kickstart; echo RAVYN-KICKSTART-BOOTSTRAP-STATUS=$?', '/bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-POST-BOOTSTRAP-PS-DONE', '/bin/launchctl kill SIGTERM system/org.ravyn.arm64-kickstart; echo RAVYN-KILL-BOOTSTRAP-STATUS=$?', '/bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-KILL-BOOTSTRAP-PS-DONE', '/bin/launchctl print system/org.ravyn.arm64-bootstrap-denied; echo RAVYN-PRINT-DENIED-BEFORE-STATUS=$?', '/bin/ravyn-bootstrap-probe; echo RAVYN-BOOTSTRAP-PROBE-STATUS=$?', '/bin/launchctl print system/org.ravyn.arm64-bootstrap-denied; echo RAVYN-PRINT-DENIED-AFTER-STATUS=$?', '/bin/launchctl bootstrap system /private/tmp/ravyn-no-such-bootstrap.plist; echo RAVYN-NOFILE-BOOTSTRAP-STATUS=$?', '/bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-PRINT-FINAL-STATUS=$?', 'echo RAVYN-LAUNCHCTL-DONE']
    if include_mutation:
        operations.insert(3, '/bin/ravyn-mutation-probe; echo RAVYN-MUTATION-PROBE-STATUS=$?')
    return operations

def group_commands(operations, max_line_bytes=GROUP_LINE_BYTES):
    """Keep each command and its $? record together within a short UART line."""
    if not operations:
        raise ValueError('At least one operation is required')
    groups = []
    pending = []
    def make_group(items):
        marker = f'RAVYN-BOOTSTRAP-GROUP-{len(groups)+1:02d}-DONE'
        return {'marker': marker, 'command': '; '.join(items+['echo '+marker])+'\n',
                'operation_count': len(items)}
    for operation in operations:
        if '\n' in operation or '\r' in operation:
            raise ValueError('Operations must be single-line commands')
        candidate = make_group(pending+[operation])
        if len(candidate['command'].encode()) > max_line_bytes and pending:
            groups.append(make_group(pending))
            pending = []
            candidate = make_group([operation])
        if len(candidate['command'].encode()) > max_line_bytes:
            raise ValueError('One atomic operation exceeds the UART line budget')
        pending.append(operation)
    groups.append(make_group(pending))
    return groups

def group_completion(text, marker, after):
    """Require a new exact output record, followed by a returned shell prompt."""
    match = re.search(r'^'+re.escape(marker)+r'\n', text[after:], re.M)
    if match is None:
        return None
    marker_end = after+match.end()
    prompt = text.find(PROMPT, marker_end)
    return prompt+len(PROMPT) if prompt >= 0 else None

class PromptCommandBatch:
    def __init__(self, groups):
        if not groups:
            raise ValueError('At least one command group is required')
        self.groups = groups
        self.index = 0
        self.after = None
        self.completed = []
    @property
    def done(self):
        return self.index == len(self.groups)
    def start(self, text):
        if self.after is not None or self.done:
            raise RuntimeError('Command batch already started')
        self.after = len(text)
        return self.groups[self.index]['command']
    def advance(self, text):
        if self.after is None:
            raise RuntimeError('Command batch has not started')
        if self.done:
            return None
        group = self.groups[self.index]
        end = group_completion(text, group['marker'], self.after)
        if end is None:
            return None
        self.completed.append({'marker': group['marker'], 'prompt_end': end})
        self.index += 1
        if self.done:
            return None
        self.after = len(text)
        return self.groups[self.index]['command']

def paced_write(sock, command, sleep=time.sleep, writable=None):
    """Bound write bursts and retain partial-write progress on a nonblocking socket."""
    if writable is None:
        writable = lambda: select.select([], [sock], [], .2)[1]
    payload = command.encode()
    if not payload.endswith(b'\n') or b'\n' in payload[:-1] or b'\r' in payload:
        raise ValueError('UART writes must contain one newline-terminated command')
    written = 0
    while written < len(payload):
        stop = min(written+WRITE_CHUNK_BYTES, len(payload))
        while written < stop:
            try:
                count = sock.send(payload[written:stop])
            except BlockingIOError:
                if not writable():
                    raise TimeoutError('UART socket did not become writable')
                continue
            if count <= 0:
                raise ConnectionError('UART socket closed during command write')
            written += count
        if written < len(payload):
            sleep(WRITE_PAUSE_SECONDS)
    return written

r=Path(__file__).resolve().parents[2]; a=r/'arm64'
p=argparse.ArgumentParser(); p.add_argument('--name',required=True); p.add_argument('--profile',required=True); p.add_argument('--seconds',type=float,default=65); p.add_argument('--expected-kernel-sha256',required=True); p.add_argument('--mutation-probe',action='store_true'); args=p.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_-]+',args.name)
profile=Path(args.profile); m=json.loads((profile/'inputs.json').read_text())
assert m['machine']=='ravyn-pi5-core' and m['cpu_override']=='neoverse-v1' and m['arm64e_optin']
assert re.fullmatch(r'[0-9a-f]{64}',args.expected_kernel_sha256)
assert m['kernel_sha256']==args.expected_kernel_sha256
assert hashlib.sha256((profile/'kernel.arm64.macho').read_bytes()).hexdigest()==m['kernel_sha256']
logs=a/'logs'; report=logs/(args.name+'.json'); assert not report.exists()
qmp=logs/(args.name+'.qmp.sock'); uart=logs/(args.name+'.uart.sock'); assert not qmp.exists() and not uart.exists()
cmd=[str(a/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-qmp','unix:'+str(qmp)+',server=on,wait=off','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot']
for name,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:
    cmd+=['-device','loader,file='+str(profile/name)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
groups=group_commands(bootstrap_operations(args.mutation_probe)); batch=PromptCommandBatch(groups)
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); started=time.monotonic()
us=qs=None; transcript=bytearray(); sent=[]; stage=0; error=None; complete=False; initial_shell=False; completion_after=0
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
    def send(s):
        count=paced_write(us,s)
        sent.append({'elapsed':time.monotonic()-started,'text':s,'bytes':count})
        print('Sent command',len(sent),'bytes='+str(count),flush=True)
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
                send(batch.start(text)); stage=3
            elif stage==3:
                command=batch.advance(text)
                if command is not None:
                    send(command)
                elif batch.done:
                    completion_after=len(text)
                    send('echo RAVYN-INTERACTIVE-COMPLETE; exit 0\n'); stage=4
            elif stage==4 and re.search(r'^RAVYN-INTERACTIVE-COMPLETE$',text[completion_after:],re.M):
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
child_pid=child.pid; qemu_exit=child.returncode; run_started=started
text=transcript.decode(errors='replace').replace('\r','')
keys=['PRINT-JOB-STATUS','PRINT-SYSTEM-STATUS','PERMISSIONS-PROBE-STATUS','PRINT-RUNNING-STATUS','KICKSTART-STATUS','KILL-STATUS','PERMISSIONS-CHECKS','PERMISSIONS-FAILURES','PERMISSIONS-NONROOT-DENIED','BOOTOUT-STATUS','PRINT-BOOTOUT-STATUS','BOOTSTRAP-STATUS','PRINT-BOOTSTRAP-STATUS','KICKSTART-BOOTSTRAP-STATUS','KILL-BOOTSTRAP-STATUS','PRINT-DENIED-BEFORE-STATUS','BOOTSTRAP-PROBE-STATUS','PRINT-DENIED-AFTER-STATUS','NOFILE-BOOTSTRAP-STATUS','PRINT-FINAL-STATUS','BOOTSTRAP-CHECKS','BOOTSTRAP-FAILURES','BOOTSTRAP-NONROOT-QUERY-ERRNO','BOOTSTRAP-NONROOT-DENIED','BOOTSTRAP-NONROOT-UID','BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS','MUTATION-PROBE-STATUS','MUTATION-CHECKS','MUTATION-FAILURES']
results={key:[int(n) for n in re.findall(r'^RAVYN-'+re.escape(key)+r'=(\d+)$',text,re.M)] for key in keys}
probe=re.search(r'RAVYN-LAUNCHD-JOB pid=(\d+) ppid=(\d+) value=(\d+)',text)
zero=['PRINT-JOB-STATUS','PRINT-SYSTEM-STATUS','PERMISSIONS-PROBE-STATUS','PRINT-RUNNING-STATUS','KICKSTART-STATUS','KILL-STATUS','BOOTOUT-STATUS','BOOTSTRAP-STATUS','PRINT-BOOTSTRAP-STATUS','KICKSTART-BOOTSTRAP-STATUS','KILL-BOOTSTRAP-STATUS','BOOTSTRAP-PROBE-STATUS','PRINT-FINAL-STATUS']
checks={key:results[key]==[0] for key in zero}
for key in ['PRINT-BOOTOUT-STATUS','PRINT-DENIED-BEFORE-STATUS','PRINT-DENIED-AFTER-STATUS']:checks[key]=results[key]==[113]
checks['missing_file_still_fails']=results['NOFILE-BOOTSTRAP-STATUS']==[5]
checks['port9_in_system_domain']=bool(re.search(r'task-special ports = \{.*?0x[0-9a-f]+\s+9\s+access\s+com\.apple\.taskgated',text,re.S))
def between(start,end):return text.split('\n'+start+'\n',1)[-1].split('\n'+end,1)[0] if '\n'+start+'\n' in text else ''
checks['initial_service_removed_after_kill']=bool(between('RAVYN-KILL-STATUS=0','RAVYN-LIFECYCLE-DONE')) and not re.search(r'^\s*\d+\s+\d+\s+\d+\s+/bin/sleep\s*$',between('RAVYN-KILL-STATUS=0','RAVYN-LIFECYCLE-DONE'),re.M)
started=between('RAVYN-KICKSTART-BOOTSTRAP-STATUS=0','RAVYN-POST-BOOTSTRAP-PS-DONE')
child=re.search(r'^\s*(\d+)\s+1\s+0\s+/bin/sleep\s*$',started,re.M)
checks['reloaded_root_service_process']=bool(child)
checks['reloaded_service_removed_after_kill']=bool(between('RAVYN-KILL-BOOTSTRAP-STATUS=0','RAVYN-KILL-BOOTSTRAP-PS-DONE')) and not re.search(r'^\s*\d+\s+\d+\s+\d+\s+/bin/sleep\s*$',between('RAVYN-KILL-BOOTSTRAP-STATUS=0','RAVYN-KILL-BOOTSTRAP-PS-DONE'),re.M)
checks['guest_permission_negatives']=results['PERMISSIONS-CHECKS']==[10] and results['PERMISSIONS-FAILURES']==[0] and results['PERMISSIONS-NONROOT-DENIED']==[1]
checks['guest_bootstrap_negatives']=results['BOOTSTRAP-CHECKS']==[3] and results['BOOTSTRAP-FAILURES']==[0] and results['BOOTSTRAP-NONROOT-QUERY-ERRNO']==[0] and results['BOOTSTRAP-NONROOT-DENIED']==[1] and results['BOOTSTRAP-NONROOT-UID']==[501] and results['BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS'] in ([1],[5])
if args.mutation_probe:
    checks['mutation_probe_passed']=results['MUTATION-PROBE-STATUS']==[0] and results['MUTATION-FAILURES']==[0] and len(results['MUTATION-CHECKS'])==1 and results['MUTATION-CHECKS'][0]>0
checks['library_service_remains_untrusted']=bool(re.search(r'system service = 0',between('RAVYN-BOOTSTRAP-STATUS=0','RAVYN-PRINT-BOOTSTRAP-STATUS=0')))
checks['interactive_shell']=bool(initial_shell and complete)
checks['runatload_probe']=bool(probe and probe.group(2)=='1')
passed=all(checks.values())
data={'status':'PASS manual root bootstrap and nonroot refusal cold regression' if passed else 'FAIL/INCOMPLETE manual bootstrap regression','profile':str(profile),'inputs':m,'checks':checks,'mutation_probe_requested':args.mutation_probe,'transport':{'groups':groups,'completed':batch.completed,'groups_complete':batch.done,'max_line_bytes':GROUP_LINE_BYTES,'write_chunk_bytes':WRITE_CHUNK_BYTES,'write_pause_seconds':WRITE_PAUSE_SECONDS},'status_records':results,'reloaded_service_pid':int(child.group(1)) if child else None,'qemu_command':cmd,'qemu_pid':child_pid,'qemu_exit':qemu_exit,'elapsed_seconds':time.monotonic()-run_started,'sent':sent,'stage':stage,'error':error,'serial':text,'raw_sha256':hashlib.sha256((logs/(args.name+'-serial.raw')).read_bytes()).hexdigest()}
report.write_text(json.dumps(data,indent=2)+'\n');print(data['status']);print(json.dumps({'checks':checks,'mutation_probe_requested':args.mutation_probe,'status_records':results},indent=2));print(text[-7500:])
raise SystemExit(0 if passed else 1)
