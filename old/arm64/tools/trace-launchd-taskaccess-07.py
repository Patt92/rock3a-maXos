#!/usr/bin/env python3
"""Read-only trace of launchd endpoint TaskSpecialPort propagation."""
import json, socket, subprocess, time
from pathlib import Path
root = Path('/mnt/build/ravynOS/arm64')
report = root / 'logs/arm-launchd-sample-short-window-live-01.json'
profile = root / 'images/arm-launchd-taskaccess-gdb-01'
base = root / 'logs/arm-launchd-taskaccess-gdb-07'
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
hbreak *0x10000ff44
commands
silent
printf "ROOTLESS-FD return=%d file=", $w0
x/s *(char**)($x20+0x38)
echo
continue
end
hbreak *0x10000715c
commands
silent
printf "TASKGATED-CHECKIN-CALL bootstrap=%lx service_ptr=%lx service=", $x0, $x1
x/s $x1
continue
end
hbreak *0x100007160
commands
silent
printf "TASKGATED-CHECKIN-RETURN kr=%x output_port=", $x0
x/wx $sp
continue
end
hbreak *0x10003d55c
commands
silent
printf "TASKSPECIALPORT-PARSE value=%ld endpoint=%lx", $x1, $x0
echo
continue
end
hbreak *0x100008028
commands
silent
printf "SERVICE-CREATE flags=%lx label=", $x6
x/s $x2
continue
end
hbreak *0x10002d950
commands
silent
printf "ENDPOINT-REGISTER domain=%lx object=%lx taskport=", $x0, $x1
x/wx $x1+0x48
printf "hostport="
x/wx $x1+0x4c
printf "flags="
x/wx $x1+0x50
printf "name-object="
x/2gx $x1+0x58
continue
end
hbreak *0x10002dafc
commands
silent
printf "TASKACCESS-TRUST name=%lx predicate=%d taskport=", $x23, $w0
x/wx $x19+0x48
continue
end
hbreak *0x10002db1c
commands
silent
printf "TASKACCESS-FILTERED name=%lx taskport=", $x23
x/wx $x19+0x48
printf "message="
x/s $x2
continue
end
hbreak *0x10002dd08
commands
silent
printf "TASKACCESS-CLAIM type=%ld domain=%lx port=%lx", $x3, $x0, $x2
echo
continue
end
continue
''')
child = subprocess.Popen(qemu, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    time.sleep(0.5)
    try:
        r = subprocess.run(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(gdb)],capture_output=True,text=True,timeout=26)
        output = r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        output = (e.stdout or b'').decode(errors='replace') + (e.stderr or b'').decode(errors='replace') + '\nGDB timed out after 26 seconds\n'
    Path(str(base) + '.txt').write_text(output)
    print(output[-16000:])
finally:
    child.terminate()
    try: child.wait(timeout=3)
    except subprocess.TimeoutExpired: child.kill(); child.wait()






