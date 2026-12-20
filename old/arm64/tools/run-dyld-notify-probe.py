#!/usr/bin/env python3
"""Isolated b470 direct dyld-MIG/Apple sample/service lifecycle cold probe."""
from pathlib import Path
import argparse, hashlib, json, re, select, socket, subprocess, time
r=Path(__file__).resolve().parents[2]; a=r/"arm64"
p=argparse.ArgumentParser()
p.add_argument("--name",required=True)
p.add_argument("--profile",type=Path,default=a/"images/arm-dyld-notify-audit-01")
p.add_argument("--seconds",type=float,default=65)
args=p.parse_args()
assert re.fullmatch(r"[A-Za-z0-9_-]+",args.name)
profile=args.profile
m=json.loads((profile/"inputs.json").read_text())
expected="b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9"
assert m["kernel_sha256"]==expected
assert hashlib.sha256((profile/"kernel.arm64.macho").read_bytes()).hexdigest()==expected
assert m["machine"]=="ravyn-pi5-core" and m["cpu_override"]=="neoverse-v1"
for proc in Path("/proc").iterdir():
    if proc.name.isdigit():
        try:
            argv=(proc/"cmdline").read_bytes().split(b"\0")
            if argv and Path(argv[0].decode()).name=="qemu-system-aarch64":
                raise RuntimeError("QEMU slot is occupied by PID "+proc.name)
        except (FileNotFoundError,ProcessLookupError,PermissionError):
            pass
logs=a/"logs"; report=logs/(args.name+".json")
qmp=logs/(args.name+".qmp.sock"); uart=logs/(args.name+".uart.sock")
assert not report.exists() and not qmp.exists() and not uart.exists()
cmd=[str(a/"build/qemu-pi5-core/qemu-system-aarch64"),
     "-machine","ravyn-pi5-core","-cpu",m["cpu_override"],"-m","8G","-smp","4",
     "-accel","tcg","-display","none","-nic","none",
     "-qmp","unix:"+str(qmp)+",server=on,wait=off",
     "-chardev","socket,id=console,path="+str(uart)+",server=on,wait=off",
     "-serial","chardev:console","-no-reboot"]
for name,addr,cpu in [("handoff.img",0x80000,True),
                      ("kernel-memory.bin",m["kernel_pa"],False),
                      ("boot-args.bin",m["boot_args_pa"],False),
                      ("device-tree.bin",m["dt_pa"],False),
                      ("ramdisk.img",m["ramdisk_pa"],False)]:
    cmd+=["-device","loader,file="+str(profile/name)+",addr="+hex(addr)+",force-raw=on"
          +(",cpu-num=0" if cpu else "")]
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
started=time.monotonic(); us=qs=None; transcript=bytearray(); sent=[]
stage=0; error=None; complete=False
try:
    def connect(path):
        s=socket.socket(socket.AF_UNIX); s.settimeout(.1)
        while time.monotonic()-started<15:
            try:
                s.connect(str(path)); s.settimeout(5); return s
            except (FileNotFoundError,ConnectionRefusedError):
                if child.poll() is not None: raise RuntimeError("QEMU exited before readiness")
                time.sleep(.01)
        raise TimeoutError(str(path))
    us=connect(uart); qs=connect(qmp)
    qf=qs.makefile("rwb",buffering=0); json.loads(qf.readline())
    qf.write(json.dumps({"execute":"qmp_capabilities"}).encode()+b"\n")
    while "return" not in json.loads(qf.readline()): pass
    us.setblocking(False)
    def send(s):
        us.sendall(s.encode())
        sent.append({"elapsed":time.monotonic()-started,"text":s})
        print("Sent stage",len(sent),flush=True)
    with (logs/(args.name+"-serial.raw")).open("xb") as cap:
        while time.monotonic()-started<args.seconds:
            if child.poll() is not None: break
            if select.select([us],[],[],.05)[0]:
                chunk=us.recv(65536)
                if not chunk: break
                transcript.extend(chunk); cap.write(chunk); cap.flush()
            text=transcript.decode(errors="replace").replace("\r","")
            if stage==0 and "RAVYN-PROMPT> " in text:
                send("set +H; echo RAVYN-DYLD-SHELL=$((9*7)); /bin/echo RAVYN-DYLD-APPLE-ECHO\n")
                stage=1
            elif stage==1 and re.search(r"^RAVYN-DYLD-APPLE-ECHO$",text,re.M):
                send("/bin/ravyn-dyld-notify-probe; echo RAVYN-DYLD-PROBE-STATUS=$?\n")
                stage=2
            elif stage==2 and re.search(r"^RAVYN-DYLD-PROBE-STATUS=\d+$",text,re.M):
                send('/bin/sleep 30 & target=$!; /usr/bin/sample "$target" 1 10 -mayDie -file /tmp/ravyn-dyld-notify-sample; echo RAVYN-DYLD-SAMPLE-STATUS=$?; kill -TERM "$target"; wait "$target"; echo RAVYN-DYLD-SAMPLE-DONE\n')
                stage=3
            elif stage==3 and re.search(r"^RAVYN-DYLD-SAMPLE-DONE$",text,re.M):
                send("/bin/launchctl print system; echo RAVYN-DYLD-PRINT-SYSTEM=$?; /bin/launchctl kickstart system/org.ravyn.arm64-kickstart; echo RAVYN-DYLD-KICKSTART=$?; /bin/launchctl print system/org.ravyn.arm64-kickstart; echo RAVYN-DYLD-PRINT-JOB=$?; /bin/launchctl kill SIGTERM system/org.ravyn.arm64-kickstart; echo RAVYN-DYLD-KILL=$?; /bin/ps -A -o pid,ppid,uid,comm; echo RAVYN-DYLD-LIFECYCLE-DONE\n")
                stage=4
            elif stage==4 and re.search(r"^RAVYN-DYLD-LIFECYCLE-DONE$",text,re.M):
                send("echo RAVYN-DYLD-COMPLETE; exit 0\n"); stage=5
            elif stage==5 and re.search(r"^RAVYN-DYLD-COMPLETE$",text,re.M):
                complete=True; break
            if "panic(" in text: break
except Exception as exc:
    error=repr(exc)
finally:
    for s in (us,qs):
        if s:
            try: s.close()
            except Exception: pass
    if child.poll() is None:
        child.terminate()
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill(); child.wait(timeout=3)
    out,err=child.communicate(timeout=5)
    (logs/(args.name+"-host.txt")).write_bytes(out+err)
text=transcript.decode(errors="replace").replace("\r","")
values={key:[int(n) for n in re.findall(r"^RAVYN-DYLD-"+key+r"=(\d+)$",text,re.M)]
        for key in ["CHECKS","FAILURES","PROBE-STATUS","SAMPLE-STATUS",
                    "PRINT-SYSTEM","KICKSTART","PRINT-JOB","KILL"]}
check_lines=re.findall(r"^RAVYN-DYLD-CHECK (PASS|FAIL) ([^\n]+)$",text,re.M)
errors=[line for line in text.splitlines()
        if ("bogus kernel message" in line and ("3456" in line or "3459" in line))
        or "task_start_peeking:" in line
        or ("dyld" in line.lower() and "notify" in line.lower() and "fail" in line.lower())]
checks={"standalone_probe_exit":values["PROBE-STATUS"]==[0],
        "all_guest_checks":values["FAILURES"]==[0] and len(check_lines)>40
                           and all(status=="PASS" for status,name in check_lines),
        "guest_check_count":values["CHECKS"]==[len(check_lines)],
        "apple_sample_exit":values["SAMPLE-STATUS"]==[0],
        "no_dyld_or_peeking_errors":not errors,
        "root_print_system":values["PRINT-SYSTEM"]==[0],
        "kickstart":values["KICKSTART"]==[0],
        "root_print_running_job":values["PRINT-JOB"]==[0],
        "kill":values["KILL"]==[0],
        "port9_taskgated":bool(re.search(r"task-special ports = \{.*?0x[0-9a-f]+\s+9\s+access\s+com\.apple\.taskgated",text,re.S)),
        "service_gone_after_kill":False,
        "completion_marker":complete}
if "\nRAVYN-DYLD-KILL=0\n" in text:
    block=text.split("\nRAVYN-DYLD-KILL=0\n",1)[-1].split("RAVYN-DYLD-LIFECYCLE-DONE",1)[0]
    checks["service_gone_after_kill"]=not bool(re.search(r"/bin/sleep(?:\s|$)",block,re.M))
data={"status":"PASS" if all(checks.values()) and not error else "FAIL/INCOMPLETE",
      "scope":"b470 direct Big Sur notification MIG and Apple sleep sampling; reference CPU, Darwin cpus=1",
      "profile":str(profile),"inputs":m,"checks":checks,"values":values,
      "guest_checks":[{"status":s,"name":n} for s,n in check_lines],
      "notification_or_peeking_errors":errors,"error":error,"stage":stage,
      "elapsed_seconds":time.monotonic()-started,"qemu_pid":child.pid,
      "qemu_exit":child.returncode,"qemu_command":cmd,"sent":sent,
      "raw_sha256":hashlib.sha256((logs/(args.name+"-serial.raw")).read_bytes()).hexdigest(),
      "serial":text}
report.write_text(json.dumps(data,indent=2)+"\n")
print(json.dumps({k:data[k] for k in ["status","checks","values","error","qemu_pid","qemu_exit","elapsed_seconds"]},indent=2))
print(text[-2500:])
raise SystemExit(0 if data["status"]=="PASS" else 1)
