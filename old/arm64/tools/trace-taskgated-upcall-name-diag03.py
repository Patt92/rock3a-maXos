#!/usr/bin/env python3
"""Resolve the target name for the first taskgated upcall in diag03."""
import json, socket, subprocess, time
from pathlib import Path

root = Path("/mnt/build/ravynOS/arm64")
report = root / "logs/arm-launchd-rootless-compat-diag03-cold-01.json"
qemu = list(json.loads(report.read_text())["qemu_command"])
if "-qmp" in qemu:
    i = qemu.index("-qmp")
    del qemu[i:i+2]
for i, arg in enumerate(qemu):
    if arg.startswith("socket,id=console,path="):
        qemu[i] = "socket,id=console,path=/mnt/build/ravynOS/arm64/logs/sol-upcall-name-diag03.uart.sock,server=on,wait=off"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
qemu += ["-S", "-gdb", f"tcp:127.0.0.1:{port}"]
kernel = root / "images/arm-launchd-rootless-compat-diag-03/kernel.arm64.macho"
gdb_path = root / "logs/sol-upcall-name-diag03.gdb"
gdb_path.write_text(f"""set architecture aarch64
set pagination off
set confirm off
file {kernel}
target remote 127.0.0.1:{port}
hbreak *0xfffffff0075a7650
commands
silent
printf "TASKGATED-UPCALL port=%lx target_pid=%u pc=%lx lr=%lx\\n", $x0, $w1, $pc, $lr
set $namebuf = (char*)$sp + 0x100
call ((void (*)(int, char*, int))0xfffffff0075b6870)((int)$w1, $namebuf, 32)
printf "TASKGATED-UPCALL target_name="
x/s $namebuf
disable 1
continue
end
continue
""")
child = subprocess.Popen(qemu, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    time.sleep(0.5)
    try:
        result = subprocess.run(["/usr/bin/gdb", "-q", "-nx", "-batch", "-x", str(gdb_path)],
                                capture_output=True, text=True, timeout=55)
        output = result.stdout + result.stderr
        print(output[-16000:])
        print(f"gdb_exit={result.returncode}")
    except subprocess.TimeoutExpired as exc:
        print((exc.stdout or b"").decode(errors="replace")[-16000:])
        print("GDB timed out after 55s")
finally:
    child.terminate()
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
