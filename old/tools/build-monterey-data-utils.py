#!/usr/bin/env python3
"""Build a prefix-aware helper and independent prefix fixtures on a new utility disk."""
from pathlib import Path
import hashlib,json,os,runpy,struct,subprocess
ROOT=Path('/mnt/build/ravynOS');WORK=ROOT/'build/yaa-materialize-data-darwin19';WORK.mkdir(exist_ok=True)
source=ROOT/'tools/yaa-materialize-data.c';binary=WORK/'yaa-materialize-data'
original=json.loads((ROOT/'build/yaa-materialize-darwin19/build-manifest.json').read_text())
cmd=[str(source) if p==str(ROOT/'tools/yaa-materialize.c') else str(binary) if p==str(ROOT/'build/yaa-materialize-darwin19/yaa-materialize') else p for p in original['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(ROOT/'build/host/lib')+':'+str(ROOT/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,check=True,env=env)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(WORK/'build-manifest.json').write_text(json.dumps({'command':cmd,'source_sha256':sha(source),'binary_sha256':sha(binary),'binary_bytes':binary.stat().st_size},indent=2)+'\n')
base=ROOT/'build/yaa-materialize-darwin19/fixture.yaa';data=base.read_bytes()
records=list(runpy.run_path(str(ROOT/'tools/inspect-yaa-records.py'))['records'](base))
prefix='System/Library/Templates/Data';result=b''
for i,r in enumerate(records):
    at=r['offset'];length=struct.unpack_from('<H',data,at+4)[0];header=data[at:at+length]
    if header[11:15]!=b'PATP':raise SystemExit('unexpected fixture field order')
    old_length=struct.unpack_from('<H',header,15)[0]
    path=(prefix+('/'+r['path'] if r['path'] else '')).encode()
    fields=header[6:11]+b'PATP'+struct.pack('<H',len(path))+path+header[17+old_length:]
    end=records[i+1]['offset'] if i+1<len(records) else len(data)
    result+=b'YAA1'+struct.pack('<H',len(fields)+6)+fields+data[at+length:end]
# An unrelated valid record must be skipped by the prefix filter.
result+=data[records[-2]['offset']:records[-1]['offset']]
(WORK/'prefix-fixture.yaa').write_bytes(result)
(WORK/'fixture.yaa').write_bytes(data)
(WORK/'fixture-expected.json').write_bytes((ROOT/'build/yaa-materialize-darwin19/fixture-expected.json').read_bytes())
run='''#!/bin/sh
set -eu
TOOL=/Volumes/.ravyn-lab/data-utils/yaa-materialize-data
LAB=/Volumes/.ravyn-lab
OUT=/Volumes/System/Volumes/Data
PREFIX=System/Library/Templates/Data
phase=${1:?phase required}
case "$phase" in extract|metadata|verify) ;; *) exit 2;; esac
mkdir -p "$LAB/data-logs" "$OUT"
for archive in /private/tmp/MONTEREY/payload/payload.*.aar; do
 name=${archive##*/}
 echo "$phase START $name" >> "$LAB/data-status"
 if "$TOOL" "$phase" "$archive" "$OUT" "$PREFIX" > "$LAB/data-logs/$phase-$name.log" 2>&1; then echo "$phase DONE $name" >> "$LAB/data-status"; else result=$?; echo "$phase FAILED $name status=$result" >> "$LAB/data-status"; exit "$result"; fi
done
echo "$phase COMPLETE" >> "$LAB/data-status"
'''
(WORK/'run-data.sh').write_text(run)
raw=WORK/'utilities.raw';vmdk=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware/monterey-root-builder/monterey-data-utils.vmdk')
if raw.exists() or vmdk.exists():raise SystemExit('refusing to overwrite existing data utility image')
with raw.open('xb') as f:f.truncate(16*1024*1024)
subprocess.run(['mkfs.fat','-F','16','-n','RAVYNDATA',str(raw)],check=True)
for p in [source,binary,WORK/'build-manifest.json',WORK/'prefix-fixture.yaa',WORK/'fixture.yaa',WORK/'fixture-expected.json',WORK/'run-data.sh']:
    subprocess.run(['mcopy','-i',str(raw),str(p),'::/'+p.name],check=True)
subprocess.run(['qemu-img','convert','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',str(raw),str(vmdk)],check=True)
subprocess.run(['qemu-img','check',str(vmdk)],check=True)
print(json.dumps({'binary_bytes':binary.stat().st_size,'binary_sha256':sha(binary),'prefix_fixture_records':len(records)+1,'selected_expected_records':len(records),'vmdk':str(vmdk),'vmdk_sha256':sha(vmdk)},indent=2))