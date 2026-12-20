#!/usr/bin/env python3
"""Build an isolated HFS+ root with our static diagnostic PID 1."""
from pathlib import Path
import argparse,subprocess,os,shutil,ast,re
r=Path(__file__).resolve().parents[2];a=r/'arm64'
p=argparse.ArgumentParser();p.add_argument('--name',required=True);args=p.parse_args()
assert re.fullmatch('[a-zA-Z0-9_-]+',args.name)
img=a/'images'/(args.name+'.hfs');assert not img.exists(),img
source=a/'tools/init-probe.S'
# Check literal write lengths so the probe cannot silently truncate its result.
s=source.read_text()
for label in ['message','heartbeat']:
 value=ast.literal_eval(re.search(label+r': .ascii (".*")',s).group(1))
 expected=int(re.search(r'add x1, x1, '+label+r'@PAGEOFF\n    mov x2, #(\d+)',s).group(1))
 assert len(value)==expected,(label,len(value),expected)
subprocess.run(['clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-c',str(source),'-o',str(a/'build/init-probe.o')],check=True)
e=os.environ.copy();e['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run([str(r/'build/Toolchains/Default.xctoolchain/usr/bin/ld64'),'-arch','arm64','-static','-e','_start','-segalign','0x4000','-pagezero_size','0x4000','-o',str(a/'build/init-probe'),str(a/'build/init-probe.o')],env=e,check=True)
with img.open('xb') as f:f.truncate(32*1024*1024)
subprocess.run([str(a/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-v','RavynARMRoot',str(img)],check=True)
tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus')
for d in ['/dev','/sbin']:subprocess.run([tool,str(img),'mkdir',d],check=True)
subprocess.run([tool,str(img),'add',str(a/'build/init-probe'),'/sbin/launchd'],check=True)
subprocess.run([tool,str(img),'chmod','755','/sbin/launchd'],check=True)
print(img)