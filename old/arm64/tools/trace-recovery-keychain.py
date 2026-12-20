from pathlib import Path
import argparse
import json
import re
import socket
import subprocess
import time

args = argparse.ArgumentParser()
args.add_argument("name")
name = args.parse_args().name
if not re.fullmatch(r"arm-recovery-[A-Za-z0-9-]+", name):
    raise SystemExit("expected an owned ARM Recovery run name")
arm=Path(__file__).resolve().parents[1]
log=arm/"logs"
raw=log/(name+"-serial.raw")
qmp_path=log/(name+".qmp.sock")
deadline=time.monotonic()+90
while time.monotonic()<deadline:
    if raw.is_file():
        match=re.search(r"RAVYN-DYLD-CACHE pid=\d+ name=\S+ base=0x[0-9a-f]+ slide=0x([0-9a-f]+)",raw.read_text(errors="replace"))
        if match:
            slide=int(match[1],16)
            break
    time.sleep(.2)
else:
    raise SystemExit("No shared-cache slide before timeout")

with socket.socket(socket.AF_UNIX) as qmp:
    qmp.settimeout(5)
    qmp.connect(str(qmp_path))
    f=qmp.makefile("rwb",buffering=0)
    f.readline()
    def execute(command,arguments=None):
        req={"execute":command}
        if arguments:
            req["arguments"]=arguments
        f.write(json.dumps(req).encode()+b"\n")
        while True:
            response=json.loads(f.readline())
            if "error" in response:
                raise RuntimeError(response)
            if "return" in response:
                return response["return"]
    execute("qmp_capabilities")
    if not execute("query-status")["running"]:
        raise SystemExit("Guest is not running")
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1",0))
        port=reserve.getsockname()[1]
    print(execute("human-monitor-command",{"command-line":f"gdbserver tcp:127.0.0.1:{port}"}),flush=True)
    gdb=log/(name+"-keychain.gdb")
    gdb.write_text(f'''set architecture aarch64
set pagination off
set confirm off
set remotetimeout 8
set $rvn_entrysp=0
define rvn_frames
  printf "caller=%#lx sp=%#lx\\n", $x30 & 0x00007fffffffffff, $sp
  set $rvn_fp=$x29
  set $rvn_depth=0
  while $rvn_depth<12 && $rvn_fp>=$sp && $rvn_fp<=$rvn_entrysp+0x1000
    printf "frame %u return=%#lx\\n", $rvn_depth, (*(unsigned long long*)($rvn_fp+8)) & 0x00007fffffffffff
    set $rvn_next=*(unsigned long long*)$rvn_fp
    if $rvn_next <= $rvn_fp
      loop_break
    end
    set $rvn_fp=$rvn_next
    set $rvn_depth=$rvn_depth+1
  end
end
target remote 127.0.0.1:{port}
hbreak *{0x18235056c+slide:#x}
commands
silent
printf "SecKeychainLogin len=%u user_ptr=%#lx pw_len=%u pw_ptr=%#lx return=%#lx\\n", $w0,$x1,$w2,$x3,$x30
set $rvn_entrysp=$sp
set $login_return=$x30 & 0x00007fffffffffff
hbreak *$login_return
commands
silent
printf "SecKeychainLogin return=%d\\n", $w0
detach
quit
end
continue
end
hbreak *{0x182368944+slide:#x}
commands
silent
printf "StorageManager::login effective uid=%u\\n", $w0
continue
end
hbreak *{0x182368948+slide:#x}
commands
silent
printf "StorageManager::login getpwuid returned %#lx\\n", $x0
if $x0 != 0
  x/s *(char **)$x0
end
continue
end
hbreak *{0x1823b2cb0+slide:#x} if $rvn_entrysp!=0 && $sp<=$rvn_entrysp && $sp>=$rvn_entrysp-0x40000
commands
silent
printf "MacOSError::throwMe code=%d\\n", $w0
rvn_frames
continue
end
hbreak *{0x18212be84+slide:#x} if $rvn_entrysp!=0 && $sp<=$rvn_entrysp && $sp>=$rvn_entrysp-0x40000
commands
silent
printf "CssmError::throwMe code=%#x\\n", $w0
rvn_frames
continue
end
continue
''')
    trace=log/(name+"-keychain-gdb.txt")
    try:
        with trace.open("x") as out:
            result=subprocess.run(["gdb","-q","-nx","-batch","-x",str(gdb)],stdout=out,stderr=subprocess.STDOUT,timeout=150)
        print("GDB exit",result.returncode,flush=True)
    finally:
        if not execute("query-status")["running"]:
            execute("cont")
        execute("human-monitor-command",{"command-line":"gdbserver none"})
    print(trace.read_text(),flush=True)

