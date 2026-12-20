#!/usr/bin/env python3
from pathlib import Path
import json,re
root=Path('/mnt/build/ravynOS')
expected={r['path']:r['fields']['data_md5'] for r in json.loads((root/'logs/monterey-probe001-records.json').read_text()) if r['type']=='F'}
log=Path('/mnt/c/Users/Whoever/Documents/ravynOS/logs/monterey-probe001-all-md5.log').read_text(errors='replace').replace('\r','')
prefix='/Volumes/.ravyn-lab/probe001/'
actual={p[len(prefix):]:h for p,h in re.findall(r'MD5 \((.*?)\) = ([0-9a-f]{32})',log) if p.startswith(prefix)}
report={'expected_files':len(expected),'actual_files':len(actual),'missing':sorted(expected.keys()-actual.keys()),'extra':sorted(actual.keys()-expected.keys()),'mismatches':[p for p in expected.keys()&actual.keys() if expected[p]!=actual[p]]}
report['passed']=len(expected)==314 and expected==actual
(root/'logs/monterey-probe001-content-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
if not report['passed']:raise SystemExit(1)
