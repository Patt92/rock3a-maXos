#!/usr/bin/env python3
"""Create a small, standalone GPT/ESP boot disk from completed local artifacts."""
from pathlib import Path
import argparse,subprocess,json,hashlib
root=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser()
parser.add_argument('--loader',required=True,type=Path)
parser.add_argument('--cache',required=True,type=Path)
parser.add_argument('--plist',required=True,type=Path)
parser.add_argument('--name',required=True)
a=parser.parse_args()
if Path(a.name).name!=a.name or not a.name or a.name in ('.','..'):parser.error('Expected an image basename')
raw=root/'images'/(a.name+'.raw');vmdk=raw.with_suffix('.vmdk')
if raw.exists() or vmdk.exists():parser.error('Refusing to overwrite an existing image')
for p in (a.loader,a.cache,a.plist):
 if not p.is_file():parser.error('Missing input: '+str(p))
with raw.open('xb') as f:f.truncate(256*1024*1024)
def run(*args):subprocess.run(list(map(str,args)),check=True)
run('sgdisk','--clear','--new=1:2048:522239','--typecode=1:ef00','--change-name=1:ravynOS EFI',raw)
run('mkfs.vfat','--offset=2048','-F','32','-n','RAVYNEFI',raw,'260096')
fs=str(raw)+'@@1048576'
for directory in ('::/EFI','::/EFI/BOOT','::/ravynOS'):run('mmd','-i',fs,directory)
for source,dest in ((a.loader,'::/EFI/BOOT/BOOTX64.EFI'),(a.cache,'::/ravynOS/kernelcache'),(a.plist,'::/ravynOS/com.ravynos.boot.plist')):run('mcopy','-i',fs,source,dest)
run('sgdisk','--verify',raw)
run('qemu-img','convert','-m','1','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',raw,vmdk)
run('qemu-img','check',vmdk)
manifest={'image':str(vmdk),'virtual_bytes':raw.stat().st_size,'sha256':hashlib.sha256(vmdk.read_bytes()).hexdigest(),'inputs':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (a.loader,a.cache,a.plist)},'runtime':'UNTESTED'}
(root/'logs'/(a.name+'.json')).write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps(manifest))
