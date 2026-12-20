from pathlib import Path
import hashlib,json,os,shutil,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
s=r/'tools/RavynSoftwareDisplay.c';shutil.copy2(w/'tools'/s.name,s)
tc=r/'build/Toolchains/Default.xctoolchain';sdk=r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
out=r/'build/libRavynSoftwareDisplay-20261023.dylib'
cmd=[str(tc/'usr/bin/clang'),'-target','x86_64-apple-darwin19.6','-mmacosx-version-min=10.15','--sysroot='+str(sdk),'--ld-path='+str(tc/'usr/bin/ld64'),'-O2','-Wall','-Wextra','-Werror','-dynamiclib','-install_name','@rpath/libRavynSoftwareDisplay.dylib',str(s),'-o',str(out)]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(tc/'usr/lib')
result=subprocess.run(cmd,env=env,capture_output=True,text=True)
report={'command':cmd,'exit':result.returncode,'stderr':result.stderr,'source_sha256':hashlib.sha256(s.read_bytes()).hexdigest(),'runtime':'UNTESTED'}
if not result.returncode:report['binary_sha256']=hashlib.sha256(out.read_bytes()).hexdigest();shutil.copy2(out,w/'build'/out.name)
for base in [r,w]:(base/'logs/software-display-library-20261023-build.json').write_text(json.dumps(report,indent=2)+'\n')
shutil.copy2(w/'tools/build-software-display-library-20261023.py',r/'tools/build-software-display-library-20261023.py')
shutil.copy2(w/'tools/queue-iosurface-probe-20261023.py',r/'tools/queue-iosurface-probe-20261023.py')
print(json.dumps(report,indent=2));raise SystemExit(result.returncode)
