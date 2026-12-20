#!/usr/bin/env python3
"""Check taskgated bootstrap_check_in and launchd TaskSpecialPort claim."""
import json, socket, subprocess, time
from pathlib import Path
root = Path('/mnt/build/ravynOS/arm64')
report = root / 'logs/arm-launchd-sample-short-window-live-01.json'
profile = root / 'images/arm-launchd-taskaccess-gdb-01'
base = root / 'logs/arm-launchd-taskaccess-gdb-02'
qemu = list(json.loads(report.read_text())['qemu_command'])
qemu = [x.replace('/mnt/build/ravynOS/arm64/images/arm-launchd-sampletrace-04/', str(profile) + '/') for x in qemu]
qemu = [x.replace('/mnt/build/ravynOS/arm64/logs/arm-launchd-sample-short-window-live-01', str(base)) for x in qemu]
if '-qmp' in qemu:
    i = qemu.index('-qmp')
    del qemu[i:i+2]
with socket.socket() as s:
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
qemu += ['-S', '-gdb', f'tcp:127.0.0.1:{port}']
gdb = Path(str(base) + '.gdb')
gdb.write_text(f'''set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:{port}
hbreak *0x100007160
commands
silent
printf "TASKGATED-CHECKIN-RESULT kr=%x output_port=", $x0
x/wx $sp
continue
end
hbreak *0x10003d55c
commands
silent
printf "TASKSPECIALPORT-PARSE value=%ld\\n", $x1
continue
end
hbreak *0x10002dd08
commands
silent
printf "TASKACCESS-CLAIM type=%ld domain=%lx port=%lx\\n", $x3, $x0, $x2
continue
end
continue
''')
child = subprocess.Popen(qemu, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    time.sleep(0.5)
    try:
        r = subprocess.run(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(gdb)],capture_output=True,text=True,timeout=32)
        output = r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        output = (e.stdout or b'').decode(errors='replace') + (e.stderr or b'').decode(errors='replace') + '\nGDB timed out after 32 seconds\n'
    Path(str(base) + '.txt').write_text(output)
    print(output[-10000:])
finally:
    child.terminate()
    try: child.wait(timeout=3)
    except subprocess.TimeoutExpired: child.kill(); child.wait()