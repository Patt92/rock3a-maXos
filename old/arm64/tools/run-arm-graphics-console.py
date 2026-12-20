#!/usr/bin/env python3
"""Own one bounded QEMU graphics console; expose its QMP/UART for inspection."""
from pathlib import Path
import argparse,hashlib,json,signal,socket,subprocess,time,re
r=Path(__file__).resolve().parents[2];a=r/"arm64";logs=a/"logs"
p=argparse.ArgumentParser();p.add_argument("--name",required=True);p.add_argument("--profile",required=True,type=Path);p.add_argument("--seconds",type=float,default=180);p.add_argument("--vnc-display",type=int,default=197);p.add_argument("--disk",type=Path,help="Attach persistent raw disk");p.add_argument("--snapshot",action="store_true",help="Use disposable snapshot mode");opts=p.parse_args()
assert re.fullmatch("[a-zA-Z0-9_-]+",opts.name) and 0<opts.seconds<=28800
profile=opts.profile.resolve();m=json.loads((profile/"inputs.json").read_text())
assert profile.is_relative_to(a/"images") and m["machine"]=="ravyn-pi5-core"
assert m.get("framebuffer") and m["cpu_override"]=="neoverse-v1"
for name,digest in m["files"].items():
    with (profile/name).open("rb") as f:
        assert hashlib.file_digest(f,"sha256").hexdigest()==digest,name
prefix=logs/opts.name;report=prefix.with_suffix(".json");assert not report.exists()
qmp=logs/(opts.name+".qmp.sock");uart=logs/(opts.name+".uart.sock");assert not qmp.exists() and not uart.exists()
raw=logs/(opts.name+"-serial.raw");host=logs/(opts.name+"-host.txt");assert not raw.exists()
fb=m["framebuffer"]
qemu=a/"build/qemu-pi5-display/qemu-system-aarch64"
machine=m["machine"]
if m.get("emulated_pointer")=="pl050":
    qemu=a/"build/recovery-utilities-88/qemu-system-aarch64-pointer"
    machine+=",x-ravyn-pointer=on"
if m.get("recovery_disk") or opts.disk:
    qemu=a/"build/recovery-utilities-88/qemu-system-aarch64-pointer"
    machine+=",x-ravyn-disk=on"
cmd=[str(qemu),"-machine",machine,"-cpu",m["cpu_override"],"-m","8G","-smp","4","-accel","tcg","-nic","none","-no-reboot","-vnc",f"127.0.0.1:{opts.vnc_display}","-L",str(a/"tools/qemu-source/pc-bios"),"-device",f"ramfb,x-ravyn-base={hex(fb['base'])},x-ravyn-width={fb['width']},x-ravyn-height={fb['height']},x-ravyn-stride={fb['stride']}","-qmp","unix:"+str(qmp)+",server=on,wait=off","-chardev","socket,id=console,path="+str(uart)+",server=on,wait=off,logfile="+str(raw),"-serial","chardev:console"]
loaders = [("handoff.img",0x80000,True),("kernel-memory.bin",m["kernel_pa"],False),("boot-args.bin",m["boot_args_pa"],False),("device-tree.bin",m["dt_pa"],False)]
if "ramdisk.img" in m.get("files", {}) and "ramdisk_pa" in m and (profile/"ramdisk.img").exists():
    loaders.append(("ramdisk.img",m["ramdisk_pa"],False))
for name,addr,cpu in loaders:
    cmd+=["-device","loader,file="+str(profile/name)+",addr="+hex(addr)+",force-raw=on"+(",cpu-num=0" if cpu else "")]
if opts.disk:
    cmd+=["-drive",f"file={str(opts.disk.resolve())},if=none,id=pdisk,format=raw" + (",snapshot=on" if opts.snapshot else "")]
for disk in m.get("aux_ramdisks",[]):
    assert disk["filename"] in ["ramdisk-Data.img","ramdisk-Volumes.img","ramdisk-Hardware.img"]
    assert disk["filename"] in m["files"]
    cmd+=["-device","loader,file="+str(profile/disk["filename"])+",addr="+hex(disk["pa"])+",force-raw=on"]
started=time.monotonic();error=None
with host.open("xb") as output:
    child=subprocess.Popen(cmd,stdout=output,stderr=subprocess.STDOUT)
    (logs/(opts.name+"-live.json")).write_text(json.dumps({"pid":child.pid,"qmp":str(qmp),"uart":str(uart),"command":cmd,"inputs":m},indent=2))
    print("Started graphics console PID",child.pid,"; bounded to",opts.seconds,"seconds",flush=True)
    def stop_console(_signal, _frame):
        raise InterruptedError('Recovery console stopped by its owning runner')

    signal.signal(signal.SIGTERM, stop_console)
    try:
        child.wait(timeout=opts.seconds)
    except (subprocess.TimeoutExpired, InterruptedError):
        try:
            s=socket.socket(socket.AF_UNIX);s.settimeout(4);s.connect(str(qmp));f=s.makefile("rwb",buffering=0);f.readline()
            for name in ["qmp_capabilities","quit"]:
                f.write(json.dumps({"execute":name}).encode()+b"\n")
                while True:
                    row=json.loads(f.readline())
                    if "return" in row or "error" in row:break
            s.close()
            child.wait(timeout=4)
        except Exception as exc:error=repr(exc)
    finally:
        if child.poll() is None:
            child.terminate()
            try:child.wait(timeout=3)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=3)
record={"status":"Bounded graphics-console capture; inspect screenshots and control records",
        "profile":str(profile),"inputs":m,"pid":child.pid,"qemu_exit":child.returncode,"qemu_command":cmd,
        "elapsed_seconds":time.monotonic()-started,"error":error,"serial_path":str(raw),
        "serial_sha256":hashlib.sha256(raw.read_bytes()).hexdigest() if raw.exists() else None}
report.write_text(json.dumps(record,indent=2)+"\n");print(json.dumps({k:record[k] for k in ["status","pid","qemu_exit","error"]}))
