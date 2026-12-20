#!/usr/bin/env python3
"""Independently re-decode the fifteen reused OTA shards and compare full SHA-256."""
from pathlib import Path
from zipfile import ZipFile
import hashlib,json,shutil,subprocess,time
ROOT=Path('/mnt/build/ravynOS')
decode=json.loads((ROOT/'build/monterey-payload-decoded/decode-manifest.json').read_text())
work=ROOT/'build/monterey-existing-shard-recheck';work.mkdir(exist_ok=True)
out=ROOT/'logs/monterey-existing-shards-recheck.json'
report={'archive':decode['archive'],'entries':{},'complete':False}
if out.exists():report=json.loads(out.read_text())
def save():
    temp=out.with_suffix('.tmp');temp.write_text(json.dumps(report,indent=2)+'\n');temp.replace(out)
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
with ZipFile(decode['archive']) as z:
    for name,item in sorted(decode['entries'].items()):
        if item['status']!='already_decoded_in_existing_tree':continue
        source=Path(item['decoded_path']);source_sha=sha(source)
        old=report['entries'].get(name,{})
        if old.get('match') and old.get('source_sha256')==source_sha:
            print(name,'previous verified match',flush=True);continue
        raw=work/(name+'.pbzx');expanded=Path(str(raw)+'.extracted')
        if raw.exists() or expanded.exists():raise SystemExit(f'preserving unexpected existing scratch files for {name}')
        print('re-decoding',name,flush=True)
        with z.open('AssetData/payloadv2/'+name) as inp,raw.open('xb') as dst:shutil.copyfileobj(inp,dst,8*1024*1024)
        result=subprocess.run([decode['ipsw'],'pbzx',str(raw)],capture_output=True,text=True)
        if result.returncode or not expanded.is_file():raise SystemExit(result.stdout+result.stderr)
        expanded_sha=sha(expanded)
        match=source_sha==expanded_sha and source.stat().st_size==expanded.stat().st_size
        report['entries'][name]={'source':str(source),'bytes':source.stat().st_size,'source_sha256':source_sha,'independent_decode_sha256':expanded_sha,'match':match}
        save()
        print(name,'match=',match,'bytes=',source.stat().st_size,flush=True)
        if not match:raise SystemExit('mismatched decoded shard; scratch preserved')
        expanded.unlink();raw.unlink()
report['complete']=len(report['entries'])==15 and all(v['match'] for v in report['entries'].values())
report['completed_at_unix']=int(time.time());save()
print('independent reused-shard verification',report['complete'],len(report['entries']),flush=True)
if not report['complete']:raise SystemExit(1)