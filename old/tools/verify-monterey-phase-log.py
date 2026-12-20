#!/usr/bin/env python3
"""Validate captured native materialization summaries against the independent archive audit."""
from pathlib import Path
import argparse,json,re
p=argparse.ArgumentParser();p.add_argument('--phase',choices=('extract','metadata','verify'),required=True);p.add_argument('--scope',choices=('system','data'),default='system');p.add_argument('--log',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
root=Path('/mnt/build/ravynOS');audit=json.loads((root/'logs/monterey-yaa-record-audit.json').read_text())
if a.scope=='data':audit=json.loads((root/'logs/monterey-data-template-audit.json').read_text())['phase_expectations']
text=a.log.read_text(errors='replace').replace('\r','')
if a.scope=='system' and 'ATTEMPT2_SOURCE_KERNEL_GENUINE_CRYPTO_WRITABLE_SWAP' in text:text=text.rsplit('ATTEMPT2_SOURCE_KERNEL_GENUINE_CRYPTO_WRITABLE_SWAP',1)[1]
pattern=re.compile(r'^'+a.phase+r' /private/tmp/MONTEREY/payload/(payload\.\d{3}\.aar) records=(\d+) files=(\d+) dirs=(\d+) symlinks=(\d+) data_bytes=(\d+) normalized_compressed=(\d+)$',re.M)
last={name:dict(zip(('records','files','dirs','symlinks','data_bytes','normalized_compressed'),map(int,values))) for name,*values in pattern.findall(text)}
errors=[]
for name,expected in audit['shards'].items():
    key=name+'.aar';actual=last.get(key)
    if actual is None:errors.append({'shard':name,'error':'missing summary'});continue
    for field,typ in (('files','F'),('dirs','D'),('symlinks','L')):
        if actual[field]!=expected.get(typ,0):errors.append({'shard':name,'field':field,'expected':expected.get(typ,0),'actual':actual[field]})
    if actual['records']!=sum(expected.values()):errors.append({'shard':name,'error':'record count mismatch'})
totals={key:sum(v[key] for v in last.values()) for key in ('records','files','dirs','symlinks','data_bytes','normalized_compressed')}
expected_bytes=0 if a.phase=='metadata' else audit['totals']['data_bytes']
if totals['data_bytes']!=expected_bytes:errors.append({'error':'global byte count mismatch','expected':expected_bytes,'actual':totals['data_bytes']})
if totals['normalized_compressed']!=audit['totals']['UF_COMPRESSED_without_decmpfs']:errors.append({'error':'compressed-flag normalization count mismatch'})
complete=bool(re.search(r'^'+a.phase+r' COMPLETE$',text,re.M))
if not complete:errors.append({'error':'phase completion not captured'})
failed=re.findall(r'^'+a.phase+r' FAILED .*$',text,re.M)
if failed:errors.append({'error':'captured failure','lines':failed})
report={'phase':a.phase,'scope':a.scope,'captured_log':str(a.log),'summarized_shards':len(last),'terminal_completion_captured':complete,'totals':totals,'errors':errors,'passed':not errors}
a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if errors:raise SystemExit(1)
