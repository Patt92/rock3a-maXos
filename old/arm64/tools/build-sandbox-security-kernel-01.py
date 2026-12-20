#!/usr/bin/env python3
"""One coordinated incremental kernel build, preserving shared outputs first."""
from pathlib import Path
import argparse,datetime,fcntl,hashlib,json,os,re,shutil,subprocess
r=Path(__file__).resolve().parents[2];a=r/"arm64"
ap=argparse.ArgumentParser();ap.add_argument("--name",required=True);args=ap.parse_args()
assert re.fullmatch(r"[A-Za-z0-9_-]+",args.name)
candidate=a/"build"/args.name;candidate.mkdir(exist_ok=False)
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        while b:=f.read(1024*1024):h.update(b)
    return h.hexdigest()
lock=(a/"build/kernel-build.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
active=[]
for proc in Path("/proc").iterdir():
    if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
    try:
        argv=[s.decode(errors="replace") for s in (proc/"cmdline").read_bytes().split(b"\0") if s]
        if not argv:continue
        name=Path(argv[0]).name
        is_kernel_driver=any(Path(s).name=="build-kernel.py" for s in argv[1:])
        is_kernel_make=name in ("make","gmake") and str(r/"src/ravynos/Kernel/xnu") in argv
        is_kernel_clang=name.startswith("clang") and any(s.startswith(str(r/"src/ravynos/Kernel/xnu")) for s in argv[1:])
        is_project_qemu=name.startswith("qemu-system-aarch64") and (argv[0].startswith(str(a)) or any(s.startswith(str(a/"images")) for s in argv[1:]))
        if is_kernel_driver or is_kernel_make or is_kernel_clang or is_project_qemu:
            active.append({"pid":int(proc.name),"argv":argv})
    except (FileNotFoundError,PermissionError,ProcessLookupError):pass
assert not active,json.dumps(active,indent=2)
preserved=[
a/"images/arm-launchd-permissions-03/kernel.arm64.macho",
a/"images/arm-launchd-permissions-03/kernel.arm64.unstripped",
a/"images/bigsur-launchd-permissions-03.hfs",
a/"images/bigsur-launchd-bootstrap-regression-01.hfs",
a/"images/bigsur-sandbox-security-01.hfs",
]
before={str(p):sha(p) for p in preserved}
assert before[str(preserved[0])]=="b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9"
obj=a/"build/xnu/DEVELOPMENT_ARM64_BCM2837"
backup=candidate/"before";backup.mkdir()
shared=[obj/"kernel.development.bcm2837",obj/"kernel.development.bcm2837.unstripped",a/"logs/kernel-build.log",a/"logs/kernel-build-command.txt"]
backups=[]
for p in shared:
    if p.is_file():
        dst=backup/p.name;shutil.copy2(p,dst)
        backups.append({"original":str(p),"backup":str(dst),"sha256":sha(dst)})
source=r/"src/ravynos/Kernel/xnu/bsd/kern/kern_ravyn_rootless.c"
meta={"started_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"active_competing_builds_or_qemu":active,
"command":["python3",str(a/"tools/build-kernel.py"),"build"],"source":str(source),"source_sha256":sha(source),
"candidate_directory":str(candidate),"shared_outputs_backed_up":backups,"preserved_inputs":before,
"runtime_tested":False}
(candidate/"build.json").write_text(json.dumps(meta,indent=2)+"\n")
with (candidate/"driver-output.txt").open("w") as log:
    completed=subprocess.run(meta["command"],cwd=r,stdout=log,stderr=subprocess.STDOUT)
meta["exit_code"]=completed.returncode
meta["finished_utc"]=datetime.datetime.now(datetime.timezone.utc).isoformat()
for name in ["kernel-build.log","kernel-build-command.txt"]:
    if (a/"logs"/name).is_file():shutil.copy2(a/"logs"/name,candidate/name)
if completed.returncode==0:
    outputs=[]
    for src,name in [(obj/"kernel.development.bcm2837","kernel.arm64.macho"),(obj/"kernel.development.bcm2837.unstripped","kernel.arm64.unstripped")]:
        dst=candidate/name;shutil.copy2(src,dst);outputs.append({"path":str(dst),"sha256":sha(dst)})
    meta["outputs"]=outputs
meta["preserved_inputs_unchanged"]={str(p):sha(p)==before[str(p)] for p in preserved}
meta["source_unchanged_during_build"]=sha(source)==meta["source_sha256"]
(candidate/"build.json").write_text(json.dumps(meta,indent=2)+"\n")
print(json.dumps(meta,indent=2))
assert all(meta["preserved_inputs_unchanged"].values())
assert meta["source_unchanged_during_build"]
raise SystemExit(completed.returncode)
