from pathlib import Path
import importlib.util,zipfile,urllib.request,zlib,hashlib,json,time,struct
r=Path('/mnt/build/ravynOS/arm64');path=r/'tools/inspect-bigsur-ipsw.py';spec=importlib.util.spec_from_file_location('ipsw',path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
out=mod.out;name='022-12376-025.dmg';dest=out/'BaseSystem.dmg';assert not dest.exists()
with zipfile.ZipFile(mod.Remote()) as z:info=z.getinfo(name)
remote=mod.Remote();remote.seek(info.header_offset);header=remote.read(30);n,e=struct.unpack_from('<HH',header,26);offset=info.header_offset+30+n+e
req=urllib.request.Request(mod.meta['url'],headers={'Range':f'bytes={offset}-{offset+info.compress_size-1}','Accept-Encoding':'identity'})
dec=zlib.decompressobj(-15);crc=0;total=0;digest=hashlib.sha256();started=time.monotonic()
with urllib.request.urlopen(req,timeout=120) as f,dest.with_suffix('.partial').open('xb') as target:
 assert f.status==206 and f.headers['Content-Range'].startswith(f'bytes {offset}-{offset+info.compress_size-1}/')
 compressed=0
 while chunk:=f.read(4*1024*1024):
  compressed+=len(chunk);data=dec.decompress(chunk);target.write(data);crc=zlib.crc32(data,crc);digest.update(data);total+=len(data)
  if compressed%(64*1024*1024)<4*1024*1024:print(f'{compressed}/{info.compress_size} compressed bytes',flush=True)
 data=dec.flush();target.write(data);crc=zlib.crc32(data,crc);digest.update(data);total+=len(data)
assert compressed==info.compress_size and total==info.file_size and crc==info.CRC and dec.eof
partial=dest.with_suffix('.partial');partial.rename(dest)
report={'url':mod.meta['url'],'member':name,'offset':offset,'compressed_bytes':compressed,'bytes':total,'sha256':digest.hexdigest(),'zip_crc32_matches':True,'full_ipsw_sha256_verified':False,'elapsed_seconds':time.monotonic()-started}
(out/'BaseSystem-extraction.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))