from pathlib import Path
import hashlib,json,runpy,struct
r=Path('/mnt/build/ravynOS')
manifest=json.loads((r/'build/monterey-payload-decoded/decode-manifest.json').read_text())
src=Path(manifest['entries']['payload.030'].get('decoded_path') or r/'build/monterey-payload-decoded/payload.030.aar')
wanted='System/Library/Extensions/Sandbox.kext/Contents/MacOS/Sandbox'
records=runpy.run_path(str(r/'tools/inspect-yaa-records.py'))['records']
out=r/'build/monterey-sandbox-analysis/Sandbox-monterey-fat'
assert not out.exists()
for rec in records(src):
 if rec['path']!=wanted:continue
 with src.open('rb') as f:
  f.seek(rec['offset']+4);header=struct.unpack('<H',f.read(2))[0]
  offset=rec['offset']+header
  for key in rec['blob_order']:
   if key=='DAT':break
   offset+=rec['fields'][key]
  f.seek(offset);data=f.read(rec['fields']['DAT'])
 assert len(data)==rec['fields']['DAT']
 out.write_bytes(data)
 report={'source_archive':str(src),'path':wanted,'record_offset':rec['offset'],'data_offset':offset,'output':str(out),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
 (r/'logs/monterey-sandbox-driver-extraction.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(report,indent=2));break
else:raise RuntimeError('record absent')
