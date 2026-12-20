#!/usr/bin/env python3
import json, socket, subprocess, time
from pathlib import Path
root = Path("/mnt/build/ravynOS/arm64")
report = root / "logs/arm-launchd-sample-short-window-live-01.json"
profile = root / "images/arm-launchd-taskaccess-gdb-01"
base = root / "logs/arm-launchd-rootless-syscalls-08"
qemu = list(json.loads(report.read_text())["qemu_command"])
qemu = [x.replace("/mnt/build/ravynOS/arm64/images/arm-launchd-sampletrace-04/", str(profile) + "/") for x in qemu]
qemu = [x.replace("/mnt/build/ravynOS/arm64/logs/arm-launchd-sample-short-window-live-01", str(base)) for x in qemu]
if "-qmp" in qemu:
    i = qemu.index("-qmp")
    del qemu[i:i+2]
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
qemu += ["-S", "-gdb", f"tcp:127.0.0.1:{port}"]
gdb = Path(str(base) + ".gdb")
gdb.write_text(f"""set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:{port}
hbreak *0xfffffff007730270 if *(unsigned long long*)*(unsigned long long*)($x1) == 0x786f62646e6153
commands
silent
set $macpol = *(unsigned long long*)($x1)
printf "MAC-SYSCALL-ENTRY policy="
x/s $macpol
printf " call=%d arg=%lx uap=%lx\\n", *(int*)($x1+8), *(unsigned long long*)($x1+16), $x1
finish
printf "MAC-SYSCALL-RETURN x0=%lx\\n", $x0
continue
end
hbreak *0x10000ff44
commands
silent
printf "ROOTLESS-FD return=%d file=", $w0
x/s *(char**)($x20+0x38)
echo
continue
end
continue
""")
child = subprocess.Popen(qemu, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    time.sleep(0.5)
    try:
        r = subprocess.run(["/usr/sbin/gdb","-q","-nx","-batch","-x",str(gdb)],capture_output=True,text=True,timeout=36)
        output = r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        output = (e.stdout or b"").decode(errors="replace") + (e.stderr or b"").decode(errors="replace") + "\nGDB timed out after 36 seconds\n"
    Path(str(base) + ".txt").write_text(output)
    print(output[-9000:])
finally:
    child.terminate()
    try: child.wait(timeout=3)
    except subprocess.TimeoutExpired: child.kill(); child.wait()
