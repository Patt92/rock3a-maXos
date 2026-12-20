from pathlib import Path
import argparse,hashlib,json,os,plistlib,struct,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=argparse.ArgumentParser();p.add_argument('--name',default='monterey-keystore-single-storage-20261024');p.add_argument('--base',default='monterey-bluetooth-controller-kpis-20261024');p.add_argument('--root',action='append');options=p.parse_args()
name=options.name;assert all(c.isalnum() or c=='-' for c in name+options.base)
args=(r/'logs'/('kernelcache-'+options.base+'-command.txt')).read_text().splitlines()
provided={}
for arg in args:
 p=Path(arg)/'Contents/Info.plist'
 if p.is_file():
  info=plistlib.loads(p.read_bytes());identifier=info['CFBundleIdentifier'];assert identifier not in provided,identifier
  provided[identifier]={'path':arg,'version':info['CFBundleVersion']}
assert provided['com.apple.iokit.IOStorageFamily']['version']=='2.1'
prefix='./System/Library/Extensions/'
index=r/'logs/catalina-core-cpio-inventory.jsonl';source_path=r/'build/catalina-CorePayload.cpio'
entries={};catalog={};stage=r/'build/keystore-single-storage-inputs-20261024';stage.mkdir(exist_ok=True)
with source_path.open('rb') as source:
 for line in index.open():
  entry=json.loads(line);path=entry['name']
  if not path.startswith(prefix):continue
  entries[path]=entry
  if path.endswith('.kext/Contents/Info.plist'):
   source.seek(entry['data_offset']);data=source.read(entry['size']);info=plistlib.loads(data);identifier=info.get('CFBundleIdentifier')
   if identifier:assert identifier not in catalog;catalog[identifier]=(path.removesuffix('/Contents/Info.plist'),info)
 selected={};pending=list(options.root or ['com.apple.driver.AppleKeyStore'])
 while pending:
  identifier=pending.pop()
  if identifier in provided or identifier in selected:continue
  assert identifier in catalog,identifier
  path,info=catalog[identifier];selected[identifier]=(path,info);pending.extend(info.get('OSBundleLibraries_x86_64',info.get('OSBundleLibraries',{})))
 records=[]
 for identifier,(path,info) in sorted(selected.items()):
  assert all(c.isalnum() or c in '.-_' for c in identifier)
  # plktool derives the executable filename from the bundle basename rather
  # than CFBundleExecutable. Preserve Apple's original basename, flattened
  # outside PlugIns, without modifying either the original plist or binary.
  bundle=stage/Path(path).name
  assert not info.get('CFBundleExecutable') or bundle.stem==info['CFBundleExecutable'],(identifier,bundle.name,info.get('CFBundleExecutable'))
  (bundle/'Contents').mkdir(parents=True,exist_ok=True)
  record={'identifier':identifier,'version':info['CFBundleVersion'],'archive_path':path,'staged':str(bundle),'dependencies':info.get('OSBundleLibraries_x86_64',info.get('OSBundleLibraries',{}))}
  for relative in ['Contents/Info.plist']+(['Contents/MacOS/'+info['CFBundleExecutable']] if info.get('CFBundleExecutable') else []):
   assert '..' not in Path(relative).parts;entry=entries[path+'/'+relative];source.seek(entry['data_offset']);data=source.read(entry['size']);assert len(data)==entry['size'] and data
   original_hash=hashlib.sha256(data).hexdigest()
   if relative.startswith('Contents/MacOS/') and data[:4]==bytes.fromhex('cafebabe'):
    count=struct.unpack_from('>I',data,4)[0];matches=[];assert 0<count<10
    for i in range(count):
     cpu,sub,offset,size,align=struct.unpack_from('>5I',data,8+i*20)
     if cpu==0x1000007:assert offset+size<=len(data);matches.append(data[offset:offset+size])
    assert len(matches)==1;data=matches[0]
   output=bundle/relative;output.parent.mkdir(parents=True,exist_ok=True)
   if output.exists():assert output.read_bytes()==data
   else:output.write_bytes(data)
   record[relative]={'original_sha256':original_hash,'link_sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
  records.append(record);args.append(str(bundle))
assert sum(1 for a in args if (Path(a)/'Contents/Info.plist').is_file() and plistlib.loads((Path(a)/'Contents/Info.plist').read_bytes()).get('CFBundleIdentifier')=='com.apple.iokit.IOStorageFamily')==1
cache=r/('images/kernelcache-'+name);assert not cache.exists();args[3]=str(cache)
report={'source':'Original authenticated Catalina19H15 Core CPIO','source_path':str(source_path),'source_size':source_path.stat().st_size,'index_sha256':hashlib.sha256(index.read_bytes()).hexdigest(),'provided':provided,'inputs':records,'single_storage_provider':provided['com.apple.iokit.IOStorageFamily'],'native_runtime':'UNTESTED','kernel':args[4]}
(r/'logs'/('kernelcache-'+name+'-command.txt')).write_text('\n'.join(args)+'\n')
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
log=r/'logs'/('kernelcache-'+name+'.log')
with log.open('w') as output:result=subprocess.run(args,cwd=r,env=env,stdout=output,stderr=subprocess.STDOUT)
report['prelink_exit']=result.returncode
if result.returncode==0:
 data=cache.read_bytes();assert data[:8]==b'compnull' and data[384:388]==bytes.fromhex('cffaedfe')
 fat=cache.with_name(cache.name+'-fat');fat.write_bytes(struct.pack('>7I',0xcafebabe,1,0x1000007,3,28,len(data),0)+data)
 report.update(cache=str(fat),cache_sha256=hashlib.sha256(fat.read_bytes()).hexdigest())
for base in (r,w):(base/'logs'/(name+'-prelink.json')).write_text(json.dumps(report,indent=2)+'\n')
print('single storage provider',report['single_storage_provider']);print('added',[(i['identifier'],i['version']) for i in records]);print('prelink_exit',result.returncode)
print('\n'.join(log.read_text().splitlines()[-35:]));raise SystemExit(result.returncode)
