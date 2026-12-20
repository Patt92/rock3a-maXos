from pathlib import Path
import argparse,hashlib,json,os,plistlib,shutil,struct,subprocess,time
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=argparse.ArgumentParser();p.add_argument('--name',default='monterey-bluetooth-controller-20261024');p.add_argument('--base',default='monterey-render-server-ports-20261024');options=p.parse_args()
name=options.name;assert all(c.isalnum() or c=='-' for c in name)
args=(r/'logs'/('kernelcache-'+options.base+'-command.txt')).read_text().splitlines()
provided={}
for arg in args:
 p=Path(arg)/'Contents/Info.plist'
 if p.is_file():
  info=plistlib.loads(p.read_bytes());identifier=info['CFBundleIdentifier'];assert identifier not in provided,identifier;provided[identifier]=arg
infos=r/'build/monterey-yaa-extract-probe-034-v3'
catalog={}
for p in infos.rglob('Info.plist'):
 if not str(p.parent.parent).endswith('.kext'):continue
 try:info=plistlib.loads(p.read_bytes())
 except (plistlib.InvalidFileException,ValueError):continue
 identifier=info.get('CFBundleIdentifier')
 if identifier:catalog.setdefault(identifier,[]).append((p,info))
# Keep the USB plumbing on its native Darwin19 ABI. These original Catalina
# binaries and codeless properties declare compatible versions for Bluetooth9;
# no storage/USB-mass-storage plugins or duplicate providers are introduced.
for bundle_name in ('IOUSBHostFamily','AppleUSBCommon','AppleBusPowerController'):
 p=r/'build/apple-keystore-inputs'/(bundle_name+'.kext')/'Contents/Info.plist';info=plistlib.loads(p.read_bytes());catalog[info['CFBundleIdentifier']]=[(p,info)]
p=r/'build/apple-keystore-inputs/IOUSBHostFamily.kext/Contents/PlugIns/AppleUSBHostPlatformProperties.kext/Contents/Info.plist';info=plistlib.loads(p.read_bytes());catalog[info['CFBundleIdentifier']]=[(p,info)]
for p in (r/'build/apple-keystore-inputs/IOUSBHostFamily.kext/Contents/PlugIns').rglob('Info.plist'):
 if not str(p.parent.parent).endswith('.kext'):continue
 info=plistlib.loads(p.read_bytes());catalog[info['CFBundleIdentifier']]=[(p,info)]
pending=['com.apple.iokit.IOBluetoothFamily'];selected={}
while pending:
 identifier=pending.pop()
 if identifier in provided or identifier in selected:continue
 choices=catalog.get(identifier,[]);assert len(choices)==1,(identifier,[(str(p),i.get('CFBundleVersion')) for p,i in choices])
 p,info=choices[0];selected[identifier]=(p,info)
 pending.extend(info.get('OSBundleLibraries_x86_64',info.get('OSBundleLibraries',{})))
stage=r/'build/monterey-bluetooth-inputs-20261024';stage.mkdir(exist_ok=True)
disk=w/'vmware/monterey-actual-root-cachepath/monterey-root-monterey-loginwindow-user501-20261022-g.vmdk'
assert not Path('/sys/block/nbd14/pid').exists();before=(disk.stat().st_size,disk.stat().st_mtime_ns)
run=lambda *a:subprocess.run(list(map(str,a)),capture_output=True,check=True).stdout
run('qemu-nbd','--read-only','--connect=/dev/nbd14',disk)
records=[]
try:
 for _ in range(100):
  if Path('/dev/nbd14p1').exists():break
  time.sleep(.1)
 assert Path('/sys/block/nbd14/ro').read_text().strip()=='1'
 for identifier,(p,info) in sorted(selected.items()):
  original=p.parent.parent;bundle=stage/original.name;target=bundle/'Contents/Info.plist';target.parent.mkdir(parents=True,exist_ok=True)
  if target.exists():assert target.read_bytes()==p.read_bytes()
  else:shutil.copy2(p,target)
  record={'identifier':identifier,'version':info['CFBundleVersion'],'original_info':str(p),'info_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'staged':str(bundle),'dependencies':info.get('OSBundleLibraries_x86_64',info.get('OSBundleLibraries',{}))}
  executable=info.get('CFBundleExecutable')
  if executable:
   if original.is_relative_to(infos):
    relative=original.relative_to(infos);assert '..' not in relative.parts and str(relative).startswith('System/Library/Extensions/')
    archive='MontereyLab/'+str(relative/'Contents/MacOS'/executable)
    data=run('7z','x','-so','/dev/nbd14p1',archive)
   else:
    source=original/'Contents/MacOS'/executable;assert source.is_relative_to(r/'build/apple-keystore-inputs')
    archive='Original Catalina CorePayload staging: '+str(source);data=source.read_bytes()
   assert 0<len(data)<50*1024*1024
   universal=stage/(original.stem+'.universal');universal.write_bytes(data)
   fat_sha=hashlib.sha256(data).hexdigest()
   if data[:4]==bytes.fromhex('cafebabe'):
    count=struct.unpack_from('>I',data,4)[0];matches=[];assert 0<count<10
    for i in range(count):
     cpu,sub,offset,size,align=struct.unpack_from('>5I',data,8+i*20)
     if cpu==0x1000007:assert offset+size<=len(data);matches.append(data[offset:offset+size])
    assert len(matches)==1;data=matches[0]
   assert data[:4]==bytes.fromhex('cffaedfe')
   output=bundle/'Contents/MacOS'/executable;output.parent.mkdir(exist_ok=True);output.write_bytes(data)
   record.update(archive=archive,universal_sha256=fat_sha,binary_sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
  records.append(record);args.append(str(bundle))
 assert before==(disk.stat().st_size,disk.stat().st_mtime_ns)
finally:run('qemu-nbd','--disconnect','/dev/nbd14')
cache=r/('images/kernelcache-'+name);assert not cache.exists();args[3]=str(cache)
report={'inputs':records,'provided_identifiers':provided,'source_root':str(disk),'read_only':True,'runtime':'UNTESTED','kernel':args[4]}
for base in (r,w):(base/'logs'/(name+'-inputs.json')).write_text(json.dumps(report,indent=2)+'\n')
(r/'logs'/('kernelcache-'+name+'-command.txt')).write_text('\n'.join(args)+'\n')
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
log=r/'logs'/('kernelcache-'+name+'.log')
with log.open('w') as f:result=subprocess.run(args,cwd=r,env=env,stdout=f,stderr=subprocess.STDOUT)
report['prelink_exit']=result.returncode
if result.returncode==0:
 data=cache.read_bytes();assert data[:8]==b'compnull' and data[384:388]==bytes.fromhex('cffaedfe')
 fat=cache.with_name(cache.name+'-fat');fat.write_bytes(struct.pack('>7I',0xcafebabe,1,0x1000007,3,28,len(data),0)+data)
 report.update(cache=str(fat),cache_sha256=hashlib.sha256(fat.read_bytes()).hexdigest())
for base in (r,w):(base/'logs'/(name+'-prelink.json')).write_text(json.dumps(report,indent=2)+'\n')
print('selected',[(i['identifier'],i['version']) for i in records]);print('prelink_exit',result.returncode)
print('\n'.join(log.read_text().splitlines()[-55:]));raise SystemExit(result.returncode)
