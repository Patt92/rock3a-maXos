#!/usr/bin/env python3
"""Build independent logical contents/metadata expectations for the Data seed tree."""
from pathlib import Path
from collections import Counter
import json,runpy
root=Path('/mnt/build/ravynOS');prefix='System/Library/Templates/Data'
records=runpy.run_path(str(root/'tools/inspect-yaa-records.py'))['records']
links=[];target=None
for line in (root/'build/monterey-root-staging/ota-metadata/links.txt').read_text().splitlines():
    if line.startswith('='):target=line[1:]
    elif line.startswith('+'):
        dest=line[1:]
        if dest.startswith(prefix+'/'):links.append((target,dest))
needed={t for t,d in links}
def selected(path):return path==prefix or path.startswith(prefix+'/')
def hash_selected(fields):return selected(fields.get('PAT','')) or fields.get('PAT') in needed
manifest=json.loads((root/'build/monterey-payload-decoded/decode-manifest.json').read_text())
entries={};sources={};shards={};compressed=0
for name,item in sorted(manifest['entries'].items()):
    path=Path(item.get('decoded_path') or Path(manifest['output'])/(name+'.aar'))
    shard_counts=Counter()
    for record in records(path,hash_data=hash_selected):
        original=record['path']
        if original in needed:sources[original]=record
        if selected(original):
            shard_counts[record['type']]+=1
            compressed+=bool(record['fields'].get('FLG',0)&0x20)
            relative=original[len(prefix):].lstrip('/')
            if any(c in relative for c in '\n\r|'):raise SystemExit('unexpected control/delimiter in Data seed path')
            entries[relative]=record
    shards[name]=dict(shard_counts)
    print('indexed Data seed from',name,flush=True)
for source,dest in links:
    if source not in sources:raise SystemExit('missing hardlink source '+source)
    relative=dest[len(prefix)+1:]
    if relative in entries:raise SystemExit('duplicate Data hardlink path')
    entry=dict(sources[source]);entry['hardlink_source']=source;entry['path']=dest
    entries[relative]=entry
counts=Counter(r['type'] for r in entries.values())
result={'source_prefix':prefix,'entries':entries,'counts':dict(counts),'seed_hardlink_paths':len(links),'logical_regular_file_bytes':sum(r['fields'].get('DAT',0) for r in entries.values() if r['type']=='F'),'policy':'Data copies are independent of System templates; compare contents and metadata without requiring inode identity across the System/Data boundary.'}
result['phase_expectations']={'shards':shards,'totals':{'data_bytes':result['logical_regular_file_bytes'],'UF_COMPRESSED_without_decmpfs':compressed}}
out=root/'logs/monterey-data-template-audit.json';out.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k!='entries'},indent=2))
