#!/usr/bin/env python3
"""Build the streaming Darwin helper and a small reproducible utility VMDK."""
from pathlib import Path
import hashlib,json,os,struct,subprocess
ROOT=Path('/mnt/build/ravynOS'); WORK=ROOT/'build/yaa-materialize-darwin19'; WORK.mkdir(exist_ok=True)
TC=ROOT/'build/Toolchains/Default.xctoolchain'; SDK=ROOT/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
source=ROOT/'tools/yaa-materialize.c';binary=WORK/'yaa-materialize'
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(ROOT/'build/host/lib')+':'+str(TC/'usr/lib')
cmd=[str(TC/'usr/bin/clang'),'-target','x86_64-apple-darwin19.6','-mmacos-version-min=10.15','--sysroot='+str(SDK),'--ld-path='+str(TC/'usr/bin/ld64'),'-O2','-Wall','-Wextra','-Werror',str(source),'-o',str(binary)]
subprocess.run(cmd,check=True,env=env)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(WORK/'build-manifest.json').write_text(json.dumps({'command':cmd,'source_sha256':sha(source),'binary_sha256':sha(binary),'binary_bytes':binary.stat().st_size},indent=2)+'\n')

def uint(k,v,w=4):return k.encode()+str(w).encode()+v.to_bytes(w,'little')
def string(k,s):
    b=s.encode();return k.encode()+b'P'+struct.pack('<H',len(b))+b
def blob(k,b):
    w=2 if len(b)<65536 else 4
    return k.encode()+(b'A' if w==2 else b'B')+len(b).to_bytes(w,'little')
def record(typ,path,data=b'',target=None,flags=0,xat=None,mode=0o755):
    h=uint('TYP',ord(typ),1)+string('PAT',path)+uint('UID',0,1)+uint('GID',20,1)+uint('MOD',mode,2)+uint('FLG',flags)+b'MTMT'+struct.pack('<qI',1710000000,123456789)
    body=b''
    if target is not None:h+=string('LNK',target)
    if typ=='F':h+=blob('DAT',data);body+=data
    if xat is not None:
        item=b'org.ravynos.staging-test\0'+xat;packed=struct.pack('<I',len(item)+4)+item
        h+=blob('XAT',packed);body+=packed
    return b'YAA1'+struct.pack('<H',len(h)+6)+h+body
content=(bytes(range(256))*8193)[:2*1024*1024+19]
fixture=record('D','')+record('D','sub')+record('F','sub/space name.bin',content,flags=0x20,xat=b'xattr-value\0binary',mode=0o644)+record('F','sub/empty',mode=0o600)+record('L','sub/link',target='space name.bin',mode=0o777)
(WORK/'fixture.yaa').write_bytes(fixture)
(WORK/'truncated.yaa').write_bytes(fixture[:-7])
(WORK/'unsafe.yaa').write_bytes(record('F','../escape',b'bad',mode=0o644))
(WORK/'hardlinks.txt').write_text('=sub/space name.bin\n+sub/hard copy.bin\n')
(WORK/'fixture-expected.json').write_text(json.dumps({'records':5,'files':2,'directories':2,'symlinks':1,'bytes':len(content),'content_md5':hashlib.md5(content).hexdigest(),'content_sha256':hashlib.sha256(content).hexdigest(),'flags_normalized':0,'uid':0,'gid':20,'mtime_seconds':1710000000},indent=2)+'\n')
runroot='''#!/bin/sh
set -eu
TOOL=/private/var/tmp/yaa-materialize
PAYLOAD=/private/tmp/MONTEREY/payload
OUT=/Volumes
LAB="$OUT/.ravyn-lab"
mkdir -p "$LAB/logs"
phase=${1:?phase required}
case "$phase" in extract|metadata|verify) ;; hardlinks|verify-links) "$TOOL" "$phase" /private/tmp/MONTEREY/metadata/links.txt "$OUT" > "$LAB/logs/$phase.log" 2>&1; echo "$phase COMPLETE" >> "$LAB/status"; exit 0;; *) exit 2;; esac
for archive in "$PAYLOAD"/payload.*.aar; do
 name=${archive##*/}
 echo "$phase START $name" >> "$LAB/status"
 if "$TOOL" "$phase" "$archive" "$OUT" > "$LAB/logs/$phase-$name.log" 2>&1; then
  echo "$phase DONE $name" >> "$LAB/status"
 else
  result=$?
  echo "$phase FAILED $name status=$result" >> "$LAB/status"
  exit "$result"
 fi
done
echo "$phase COMPLETE" >> "$LAB/status"
'''
(WORK/'run-root.sh').write_text(runroot)
raw=WORK/'utilities.raw';vmdk=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware/monterey-root-builder/monterey-utils.vmdk')
if raw.exists() or vmdk.exists():raise SystemExit('refusing to overwrite utility disk')
with raw.open('xb') as f:f.truncate(16*1024*1024)
subprocess.run(['mkfs.fat','-F','16','-n','RAVYNUTIL',str(raw)],check=True)
for p in [binary,source,WORK/'build-manifest.json',WORK/'fixture.yaa',WORK/'truncated.yaa',WORK/'unsafe.yaa',WORK/'hardlinks.txt',WORK/'fixture-expected.json',WORK/'run-root.sh']:
    subprocess.run(['mcopy','-i',str(raw),str(p),'::/'+p.name],check=True)
subprocess.run(['qemu-img','convert','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',str(raw),str(vmdk)],check=True)
subprocess.run(['qemu-img','check',str(vmdk)],check=True)
print(json.dumps({'binary':str(binary),'binary_bytes':binary.stat().st_size,'binary_sha256':sha(binary),'utility_vmdk':str(vmdk),'utility_vmdk_sha256':sha(vmdk)},indent=2))