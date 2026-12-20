#!/usr/bin/env python3
from pathlib import Path
import argparse,base64,json,gzip
p=argparse.ArgumentParser()
p.add_argument('--label',default='surface')
p.add_argument('--binary',default='iosurface-native-probe-20261023')
p.add_argument('--guest-path',default='/System/Volumes/Data/cores/iosurface-native-probe')
p.add_argument('--queue',type=Path)
p.add_argument('--arguments',default='')
p.add_argument('--no-execute',action='store_true')
p.add_argument('--chunk-size',type=int,default=400)
p.add_argument('--gzip',action='store_true')
a=p.parse_args()
assert 32<=a.chunk_size<=400
assert a.label.isalnum() and '/' not in a.binary and '\\' not in a.binary
assert a.guest_path.startswith('/System/Volumes/Data/cores/')
w=Path(r'C:\Users\Whoever\Documents\ravynOS')
queue=a.queue or w/'build/monterey-iosurface-session-20261023-k-commands.json'
items=json.loads(queue.read_text())
prefix=a.label+'_upload'
temp_guest='/tmp/'+a.label+'-probe.b64'
assert not any(x['id'].startswith(prefix) for x in items)
items.append({'id':prefix+'_reset','command':': > '+temp_guest})
payload=(w/'build'/a.binary).read_bytes()
if a.gzip:payload=gzip.compress(payload,mtime=0)
blob=base64.b64encode(payload).decode()
for i in range(0,len(blob),a.chunk_size):
    items.append({'id':prefix+'_'+str(i//a.chunk_size).zfill(3),'command':"printf '%s' '"+blob[i:i+a.chunk_size]+"' >> "+temp_guest})
finish='base64 -D '+temp_guest+(' | /usr/bin/gzip -dc' if a.gzip else '')+' > '+a.guest_path+'; chmod 755 '+a.guest_path+'; shasum -a 256 '+a.guest_path
if not a.no_execute: finish+='; '+a.guest_path+' '+a.arguments
items.append({'id':a.label+'_native_probe','command':finish})
temp=queue.with_suffix('.tmp')
temp.write_text(json.dumps(items,indent=2)+'\n');temp.replace(queue)
print('queued_native_surface_probe_commands='+str(len(items)))
