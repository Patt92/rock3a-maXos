from pathlib import Path
import urllib.request,json,io,zipfile,hashlib
r=Path('/mnt/build/ravynOS/arm64');out=r/'downloads/bigsur-11.6-20G165';out.mkdir(parents=True,exist_ok=True)
d=json.load(urllib.request.urlopen('https://api.ipsw.me/v4/device/MacBookAir10,1?type=ipsw'));meta=next(x for x in d['firmwares'] if x['version']=='11.6');(out/'firmware-index.json').write_text(json.dumps(meta,indent=2))
class Remote(io.RawIOBase):
 def __init__(self):self.pos=0;self.size=meta['filesize'];self.requests=[]
 def readable(self):return True
 def seekable(self):return True
 def tell(self):return self.pos
 def seek(self,n,whence=0):
  self.pos=n if whence==0 else self.pos+n if whence==1 else self.size+n
  return self.pos
 def read(self,n=-1):
  if n<0:n=self.size-self.pos
  if not n:return b''
  start=self.pos;end=min(start+n,self.size)-1
  req=urllib.request.Request(meta['url'],headers={'Range':f'bytes={start}-{end}','Accept-Encoding':'identity'})
  with urllib.request.urlopen(req,timeout=90) as f:
   assert f.status==206,(f.status,dict(f.headers))
   assert f.headers['Content-Range'].startswith(f'bytes {start}-{end}/'),dict(f.headers)
   data=f.read();assert len(data)==end-start+1
  self.requests.append({'start':start,'end':end,'bytes':len(data)});self.pos+=len(data);return data
remote=Remote()
with zipfile.ZipFile(remote) as z:
 rows=[{'name':i.filename,'size':i.file_size,'compressed':i.compress_size,'method':i.compress_type} for i in z.infolist()];(out/'zip-directory.json').write_text(json.dumps(rows,indent=2))
 for name in ['BuildManifest.plist','Restore.plist']:
  data=z.read(name);(out/name).write_bytes(data)
 print(json.dumps([x for x in rows if x['name'].endswith('.dmg') or x['name']=='BuildManifest.plist'],indent=2))
(out/'range-requests.json').write_text(json.dumps(remote.requests,indent=2))