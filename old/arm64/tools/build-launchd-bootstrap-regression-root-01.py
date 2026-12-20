#!/usr/bin/env python3
"""Build scalar bootstrap guest probe and add it to an isolated HFS derivative; never run QEMU."""
from pathlib import Path
import argparse,hashlib,json,os,plistlib,re,shutil,subprocess
r=Path(__file__).resolve().parents[2];a=r/'arm64'
p=argparse.ArgumentParser();p.add_argument('--base',required=True,type=Path);p.add_argument('--name',required=True);args=p.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_-]+',args.name)
out=a/'build'/args.name;out.mkdir(exist_ok=False)
img=a/'images'/(args.name+'.hfs');assert not img.exists()
source=a/'tools/bootstrap-query-probe.c';obj=out/'probe.o';binary=out/'probe'
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
compile=['/usr/bin/clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-mgeneral-regs-only','-ffreestanding','-fno-stack-protector','-fno-builtin','-O2','-Wall','-Wextra','-Werror','-c',str(source),'-o',str(obj)]
link=[str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(binary),str(obj)]
for cmd in (compile,link):subprocess.run(cmd,env=env,check=True)
(out/'probe-disassembly.txt').write_text(subprocess.run(['/usr/bin/llvm-objdump','--disassemble',str(binary)],check=True,capture_output=True,text=True).stdout)
plist={'Label':'org.ravyn.arm64-bootstrap-denied','ProgramArguments':['/bin/sleep','45'],'RunAtLoad':False,'StandardOutPath':'/dev/null','StandardErrorPath':'/dev/null'}
plist_path=out/'org.ravyn.arm64-bootstrap-denied.plist';plist_path.write_bytes(plistlib.dumps(plist))
base_sha=hashlib.sha256(args.base.read_bytes()).hexdigest();shutil.copyfile(args.base,img)
hfsplus=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
def hfs(*args):return subprocess.run([hfsplus,str(img),*args],check=True,capture_output=True,text=True)
for local,guest,mode in [(binary,'/bin/ravyn-bootstrap-probe','755'),(plist_path,'/private/tmp/org.ravyn.arm64-bootstrap-denied.plist','644')]:
 hfs('add',str(local),guest);hfs('chmod',mode,guest);readback=out/(local.name+'.readback');hfs('extract',guest,str(readback));assert readback.read_bytes()==local.read_bytes()
assert hashlib.sha256(args.base.read_bytes()).hexdigest()==base_sha
meta={'status':'isolated root and guest probe prepared; native runtime pending','base_root':str(args.base),'base_root_sha256':base_sha,'root':str(img),'root_sha256':hashlib.sha256(img.read_bytes()).hexdigest(),'probe_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'probe_source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'negative_plist_sha256':hashlib.sha256(plist_path.read_bytes()).hexdigest(),'negative_plist_not_preloaded':True,'readbacks_match':True,'commands':[compile,link]}
(out/'build.json').write_text(json.dumps(meta,indent=2)+'\n');print(json.dumps(meta,indent=2))
