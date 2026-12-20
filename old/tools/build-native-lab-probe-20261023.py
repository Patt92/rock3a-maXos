from pathlib import Path
import argparse,hashlib,json,os,shutil,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--name',required=True);a=p.parse_args()
assert '/' not in a.name and '..' not in a.name
tc=r/'build/Toolchains/Default.xctoolchain';sdk=r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
s=r/a.source;b=r/'build'/a.name
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(tc/'usr/lib')
cmd=[str(tc/'usr/bin/clang'),'-target','x86_64-apple-darwin19.6','-mmacosx-version-min=10.15','--sysroot='+str(sdk),'--ld-path='+str(tc/'usr/bin/ld64'),'-O2','-Wall','-Wextra','-Werror',str(s),'-o',str(b)]
done=subprocess.run(cmd,env=env,capture_output=True,text=True)
report={'command':cmd,'exit':done.returncode,'stderr':done.stderr,'source_sha256':hashlib.sha256(s.read_bytes()).hexdigest(),'runtime':'UNTESTED'}
if done.returncode==0:
 report['binary_sha256']=hashlib.sha256(b.read_bytes()).hexdigest();shutil.copy2(b,w/'build'/b.name)
for base in (r,w):(base/'logs'/(a.name+'-build.json')).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2));raise SystemExit(done.returncode)
