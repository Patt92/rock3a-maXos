#!/usr/bin/env python3
from pathlib import Path
from collections import Counter
import json,runpy
root=Path('/mnt/build/ravynOS');records=runpy.run_path(str(root/'tools/inspect-yaa-records.py'))['records']
groups=[];current=None
for line in (root/'build/monterey-root-staging/ota-metadata/links.txt').read_text().splitlines():
    if line.startswith('='):current={'source':line[1:],'paths':[]};groups.append(current)
    elif line.startswith('+') and current is not None:current['paths'].append(line[1:])
    else:raise SystemExit('malformed hardlink line')
wanted={g['source'] for g in groups};types={};symlinks=set();non_directories=set();directories=set()
manifest=json.loads((root/'build/monterey-payload-decoded/decode-manifest.json').read_text())
for name,item in sorted(manifest['entries'].items()):
    source=Path(item.get('decoded_path') or Path(manifest['output'])/(name+'.aar'))
    for r in records(source):
        if r['path'] in wanted:types[r['path']]=r['type']
        (directories if r['type']=='D' else non_directories).add(r['path'])
        if r['type']=='L':symlinks.add(r['path'])
    print('typed',name,flush=True)
paths=[p for g in groups for p in g['paths']]
conflicts=[]
for path in wanted|set(paths):
    parts=path.split('/')
    for i in range(1,len(parts)):
        parent='/'.join(parts[:i])
        if parent in symlinks:conflicts.append({'path':path,'symlink_parent':parent});break
report={'groups':len(groups),'unique_sources':len(wanted),'additional_paths':len(paths),'unique_additional_paths':len(set(paths)),'duplicate_additional_paths':len(paths)-len(set(paths)),'source_type_counts':dict(Counter(types.values())),'missing_sources':sorted(wanted-types.keys()),'symlink_parent_conflicts':len(conflicts),'conflict_examples':conflicts[:20]}
bom=set()
for line in (root/'build/monterey-root-staging/post-bom-ipsw-list.txt').read_text().splitlines():
    fields=line.split(maxsplit=4)
    if len(fields)==5 and len(fields[0])>=10 and fields[1][:4].isdigit() and fields[1][4:5]=='-':bom.add(fields[4])
expected=non_directories|set(paths)
report.update({'post_bom_path_count':len(bom),'expected_file_and_link_paths':len(expected),'bom_missing_expected':len(expected-bom),'bom_unexpected':len(bom-expected),'missing_bom_examples':sorted(expected-bom)[:10],'unexpected_bom_examples':sorted(bom-expected)[:10],'all_nonempty_directory_paths_absent_from_file_bom':not bool((directories-{''})&bom)})
(root/'logs/monterey-hardlink-layout-audit.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
if report['missing_sources'] or report['duplicate_additional_paths'] or conflicts or report['bom_missing_expected'] or report['bom_unexpected']:raise SystemExit(1)