from pathlib import Path
import json,runpy,struct,hashlib
r=Path('/mnt/build/ravynOS');manifest=json.loads((r/'build/monterey-payload-decoded/decode-manifest.json').read_text())
src=Path(manifest['entries']['payload.032'].get('decoded_path') or Path(manifest['output'])/'payload.032.aar');records=runpy.run_path(str(r/'tools/inspect-yaa-records.py'))['records']
targets={'usr/libexec/xpcproxy':'xpcproxy','usr/sbin/notifyd':'notifyd'};report=[]
for rec in records(src):
 if rec['path'] not in targets:continue
 out=r/'build/monterey-userspace-abort-analysis'/targets.pop(rec['path']);assert not out.exists()
 with src.open('rb') as f:
  f.seek(rec['offset']+4);header=struct.unpack('<H',f.read(2))[0];offset=rec['offset']+header
  for key in rec['blob_order']:
   if key=='DAT':break
   offset+=rec['fields'][key]
  f.seek(offset);data=f.read(rec['fields']['DAT'])
 assert len(data)==rec['fields']['DAT'];out.write_bytes(data)
 report.append({'source':str(src),'path':rec['path'],'record_offset':rec['offset'],'data_offset':offset,'output':str(out),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
 if not targets:break
assert not targets,targets
(r/'logs/monterey-notifyd-launcher-extraction.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
