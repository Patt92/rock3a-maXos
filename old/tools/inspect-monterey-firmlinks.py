#!/usr/bin/env python3
from pathlib import Path
import json,runpy
root=Path('/mnt/build/ravynOS')
records=runpy.run_path(str(root/'tools/inspect-yaa-records.py'))['records']
firm=list(records(root/'build/monterey-root-staging/ota-metadata/firmlinks_payload'))
wanted={r['path'] for r in firm} | {'System/Library/Templates/Data/'+r['path'] for r in firm}
source=root/'build/monterey-yaa/000/21H1320__MacOS/AssetData/payloadv2/payload.000'
found={r['path']:r for r in records(source) if r['path'] in wanted}
report=[]
for r in firm:
    main=found.get(r['path'])
    report.append({'path':r['path'],'firmlink_record_type':r['type'],'firmlink_xattrs':r['xattrs'],'main_payload_type':main['type'] if main else None,'main_payload_xattrs':main['xattrs'] if main else None,'data_template_type':found.get('System/Library/Templates/Data/'+r['path'],{}).get('type'),'firmlink_owner_mode_flags':{k:r['fields'].get(k) for k in ('UID','GID','MOD','FLG')}})
out={'entries':report,'all_have_physical_directory_in_main_payload':all(x['main_payload_type']=='D' for x in report),'hfs_single_volume_policy':'The main payload supplies System/Library/Templates/Data seed files. Initialize the Data tree and explicitly implement/test the HFS layout; do not install APFS cross-volume firmlink attributes blindly.'}
(root/'logs/monterey-firmlink-layout-audit.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))