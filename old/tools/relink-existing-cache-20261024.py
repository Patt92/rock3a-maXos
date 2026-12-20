from pathlib import Path
import argparse,hashlib,json,os,plistlib,struct,subprocess
p=argparse.ArgumentParser();p.add_argument('--name',required=True);p.add_argument('--inputs',required=True);p.add_argument('--kernel',required=True);p.add_argument('--add-bundle',action='append',default=[]);a=p.parse_args()
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
assert all(c.isalnum() or c=='-' for c in a.name+a.inputs+a.kernel)
args=(r/'logs'/('kernelcache-'+a.inputs+'-command.txt')).read_text().splitlines()
cache=r/'images'/('kernelcache-'+a.name);kernel=r/'build'/('kernel-'+a.kernel)
assert kernel.is_file() and not cache.exists() and len(args)>5
def bundle_start(command):
 index=1
 allowed={'--monterey-sandbox-v80','--monterey-endpointsecurity-v80','--monterey-amfi-v80','--monterey-image4-v80'}
 while index<len(command) and command[index].startswith('--'):
  assert command[index] in allowed,command[index]
  index+=1
 assert len(command)>index+2
 return index+2
start=bundle_start(args)
args[start-2]=str(cache);args[start-1]=str(kernel)
base_args=(r/'logs'/('kernelcache-'+a.kernel+'-command.txt')).read_text().splitlines()
base_bundles={}
for arg in base_args[bundle_start(base_args):]:
 info_path=Path(arg)/'Contents/Info.plist'
 if info_path.is_file():base_bundles[plistlib.loads(info_path.read_bytes())['CFBundleIdentifier']]=arg
for i in range(start,len(args)):
 info_path=Path(args[i])/'Contents/Info.plist'
 if info_path.is_file():
  identifier=plistlib.loads(info_path.read_bytes())['CFBundleIdentifier']
  if identifier in base_bundles:args[i]=base_bundles[identifier]
for relative in a.add_bundle:
 bundle=(r/'build'/relative).resolve();assert bundle.is_relative_to(r/'build') and (bundle/'Contents/Info.plist').is_file()
 args.append(str(bundle))
bundles={}
for arg in args[start:]:
 bundle=Path(arg);info_path=bundle/'Contents/Info.plist'
 if not info_path.is_file():continue
 info=plistlib.loads(info_path.read_bytes());identifier=info['CFBundleIdentifier'];assert identifier not in bundles,identifier
 files={'Contents/Info.plist':hashlib.sha256(info_path.read_bytes()).hexdigest()}
 if info.get('CFBundleExecutable') or (bundle/'Contents/MacOS'/bundle.stem).is_file():
  # Match plktool's basename-derived executable lookup, including generated
  # KPI pseudoextensions whose CFBundleExecutable is a descriptive label.
  binary=bundle/'Contents/MacOS'/bundle.stem
  if not binary.is_file():binary=bundle/'Contents/MacOS'/info['CFBundleExecutable']
  if not binary.is_file():binary=bundle/info['CFBundleExecutable']
  assert binary.is_file(),binary;files[str(binary.relative_to(bundle))]=hashlib.sha256(binary.read_bytes()).hexdigest()
 bundles[identifier]={'version':info['CFBundleVersion'],'path':str(bundle),'files':files}
assert bundles['com.apple.iokit.IOStorageFamily']['version']=='2.1'
command=r/'logs'/('kernelcache-'+a.name+'-command.txt');command.write_text('\n'.join(args)+'\n')
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
log=r/'logs'/('kernelcache-'+a.name+'.log')
with log.open('w') as output:result=subprocess.run(args,cwd=r,env=env,stdout=output,stderr=subprocess.STDOUT)
report={'input_command':str(r/'logs'/('kernelcache-'+a.inputs+'-command.txt')),'kernel':str(kernel),'kernel_sha256':hashlib.sha256(kernel.read_bytes()).hexdigest(),'bundles':bundles,'prelink_exit':result.returncode,'native_runtime':'UNTESTED'}
if result.returncode==0:
 data=cache.read_bytes();assert data[:8]==b'compnull' and data[384:388]==bytes.fromhex('cffaedfe')
 fat=cache.with_name(cache.name+'-fat');fat.write_bytes(struct.pack('>7I',0xcafebabe,1,0x1000007,3,28,len(data),0)+data)
 report.update(cache=str(fat),cache_sha256=hashlib.sha256(fat.read_bytes()).hexdigest())
for base in (r,w):(base/'logs'/(a.name+'-prelink.json')).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='bundles'},indent=2));print('unique_bundles',len(bundles));print('\n'.join(log.read_text().splitlines()[-12:]));raise SystemExit(result.returncode)
