#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,os,shutil,subprocess
r=Path('/mnt/build/ravynOS')
w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
tc=r/'build/Toolchains/Default.xctoolchain'
sdk=r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
s=r/'tools/stackshot-read.c'
b=r/'build/stackshot-read-20261023'
env=os.environ.copy()
env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(tc/'usr/lib')
cmd=[str(tc/'usr/bin/clang'),'-target','x86_64-apple-darwin19.6','-mmacosx-version-min=10.15','--sysroot='+str(sdk),'--ld-path='+str(tc/'usr/bin/ld64'),'-O2','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations',str(s),'-o',str(b)]
p=subprocess.run(cmd,env=env,capture_output=True,text=True)
report={'command':cmd,'exit':p.returncode,'stderr':p.stderr,'source_sha256':hashlib.sha256(s.read_bytes()).hexdigest(),'native_runtime':'UNTESTED'}
if not p.returncode:
    report.update(binary_sha256=hashlib.sha256(b.read_bytes()).hexdigest(),binary_bytes=b.stat().st_size)
    shutil.copy2(b,w/'build'/b.name)
text=json.dumps(report,indent=2)+'\n'
(r/'logs/stackshot-read-build-20261023.json').write_text(text)
(w/'logs/stackshot-read-build-20261023.json').write_text(text)
print(text)
raise SystemExit(p.returncode)
