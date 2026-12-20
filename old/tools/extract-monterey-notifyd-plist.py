from pathlib import Path
import json,runpy,struct,hashlib,plistlib
r=Path('/mnt/build/ravynOS');m=json.loads((r/'build/monterey-payload-decoded/decode-manifest.json').read_text());name='payload.034'
src=Path(m['entries'][name].get('decoded_path') or Path(m['output'])/(name+'.aar'));records=runpy.run_path(str(r/'tools/inspect-yaa-records.py'))['records']
wanted='System/Library/LaunchDaemons/com.apple.notifyd.plist'
for rec in records(src):
 if rec['path']!=wanted:continue
 with src.open('rb') as f:
  f.seek(rec['offset']+4);hlen=struct.unpack('<H',f.read(2))[0];off=rec['offset']+hlen
  for key in rec['blob_order']:
   if key=='DAT':break
   off+=rec['fields'][key]
  f.seek(off);data=f.read(rec['fields']['DAT'])
 out=r/'build/monterey-userspace-abort-analysis/com.apple.notifyd.plist';out.write_bytes(data)
 p=plistlib.loads(data)
 (r/'logs/monterey-notifyd-plist.json').write_text(json.dumps({'source':str(src),'path':wanted,'record_offset':rec['offset'],'data_offset':off,'output':str(out),'sha256':hashlib.sha256(data).hexdigest(),'plist':p},indent=2)+'\n')
 print(json.dumps(p,indent=2));break
else:raise RuntimeError('notifyd plist absent')
