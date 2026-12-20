#!/usr/bin/env python3
"""Trace TaskSpecialPort parsing and task-access MachService claim in Apple launchd."""
import json
import socket
import subprocess
import time
from pathlib import Path

root = Path("/mnt/build/ravynOS/arm64")
report = root / "logs/arm-launchd-sample-short-window-live-01.json"
profile = root / "images/arm-launchd-taskaccess-gdb-01"
log_base = root / "logs/arm-launchd-taskaccess-gdb-01"
qemu = list(json.loads(report.read_text())["qemu_command"])
old_profile = "/mnt/build/ravynOS/arm64/images/arm-launchd-sampletrace-04/"
new_profile = str(profile) + "/"
old_log = "/mnt/build/ravynOS/arm64/logs/arm-launchd-sample-short-window-live-01"
new_log = str(log_base)
qemu = [arg.replace(old_profile, new_profile).replace(old_log, new_log) for arg in qemu]
for flag in ("-d", "-D", "-qmp"):
    if flag in qemu:
        index = qemu.index(flag)
        del qemu[index:index + 2]
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
qemu += ["-S", "-gdb", f"tcp:127.0.0.1:{port}"]
gdb = Path(str(log_base) + ".gdb")
gdb.write_text(f'''set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:{port}
hbreak *0x10003d55c
commands
silent
printf "TASKSPECIALPORT-PARSE value=%ld x0=%lx\\n", $x1, $x0
continue
end
hbreak *0x10002dd08
commands
silent
printf "TASKACCESS-CLAIM service_type=%ld domain=%lx port=%lx\\n", $x3, $x0, $x2
continue
end
continue
''')
child = subprocess.Popen(qemu, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    time.sleep(0.5)
    try:
        result = subprocess.run(["/usr/sbin/gdb", "-q", "-nx", "-batch", "-x", str(gdb)], capture_output=True, text=True, timeout=32)
        output = result.stdout + result.stderr
        rc = result.returncode
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b"").decode(errors="replace") + (exc.stderr or b"").decode(errors="replace") + "\nGDB timed out after 32 seconds\n"
        rc = None
    Path(str(log_base) + ".txt").write_text(output)
    print(output[-12000:])
    print(f"gdb_exit={rc}")
finally:
    child.terminate()
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()