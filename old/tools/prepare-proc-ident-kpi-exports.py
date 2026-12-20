from pathlib import Path
import shutil,json,hashlib,subprocess
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-proc-ident-before"
for file,names in [("config/BSDKernel.exports",["_proc_find_ident"]),("config/Private.exports",["_proc_is_translated","_proc_isinitproc"])]:
 p=x/file;dest=b/file;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
 lines=p.read_text().splitlines()
 for name in names:
  assert name not in lines
  after="_proc_find" if name=="_proc_find_ident" else "_proc_uniqueid"
  index=lines.index(after);lines.insert(index+1,name)
 p.write_text("\n".join(lines)+"\n")
p=r/"tools/prelink-drivers.py";shutil.copy2(p,r/"build/prelink-drivers-before-proc-ident.py")
t=p.read_text().replace('parser.add_argument("--kernel",','parser.add_argument("--monterey-proc-ident", action="store_true", help="Export implemented Monterey process-identity KPIs through legacy interfaces")\nparser.add_argument("--kernel",',1)
needle='        if (options.apple_security or options.apple_corecrypto) and info["CFBundleIdentifier"] == "com.apple.kpi.private":'
assert needle in t
replacement='''        names = []
        if info["CFBundleIdentifier"] == "com.apple.kpi.private":
            if options.apple_security or options.apple_corecrypto:
                names += ["_pmap_in_ppl", "_pmap_claim_reserved_ppl_page", "_pmap_free_reserved_ppl_page"]
            if options.monterey_proc_ident:
                names += ["_proc_is_translated", "_proc_isinitproc"]
        elif info["CFBundleIdentifier"] == "com.apple.kpi.bsd" and options.monterey_proc_ident:
            names += ["_proc_find_ident"]
        if names:'''
t=t.replace(needle,replacement,1)
t=t.replace('            names = ["_pmap_in_ppl", "_pmap_claim_reserved_ppl_page", "_pmap_free_reserved_ppl_page"]\n','',1)
p.write_text(t)
files=["bsd/kern/kern_proc.c","bsd/sys/proc.h","bsd/sys/proc_internal.h","config/BSDKernel.exports","config/Private.exports"]
patch=[]
for file in files:
 q=subprocess.run(["diff","-u","--label","a/"+file,"--label","b/"+file,str(b/file),str(x/file)],text=True,capture_output=True);assert q.returncode==1;patch.append(q.stdout)
(r/"patches/monterey-proc-ident.patch").write_text("".join(patch))
q=subprocess.run(["diff","-u","--label","a/tools/prelink-drivers.py","--label","b/tools/prelink-drivers.py",str(r/"build/prelink-drivers-before-proc-ident.py"),str(p)],text=True,capture_output=True);assert q.returncode==1
(r/"patches/monterey-proc-ident-prelink.patch").write_text(q.stdout)
