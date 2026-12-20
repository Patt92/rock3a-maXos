#!/usr/bin/env python3
from pathlib import Path
import argparse,hashlib,json,os,plistlib,shutil,struct,subprocess
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=argparse.ArgumentParser()
p.add_argument('--name',default='monterey-iosurface302-kpis-mac-v80-20261023')
p.add_argument('--with-smc',action='store_true')
options=p.parse_args()
name=options.name
assert '/' not in name and '..' not in name
kernel=r/('build/kernel-'+name)
if kernel.exists():
 assert kernel.read_bytes()==(r/'build/obj/Kernel/xnu/RELEASE_X86_64/kernel').read_bytes()
else:
 shutil.copy2(r/'build/obj/Kernel/xnu/RELEASE_X86_64/kernel',kernel)
 shutil.copy2(r/'build/obj/Kernel/xnu/RELEASE_X86_64/kernel.unstripped',kernel.with_name(kernel.name+'-unstripped'))
symbols=set(line.split()[-1] for line in subprocess.check_output(['llvm-nm','--defined-only',str(kernel)],text=True).splitlines() if line.split())
exports={
 'com.apple.kpi.iokit':['__ZN9IOServicenwEm','__ZN9IOServicedlEPvm','_IOMallocZeroData','__ZN18IOMemoryDescriptor15getDMAMapLengthEPy',
  '__ZN18IOMemoryDescriptor15getDescriptorIDEv','__ZN18IOMemoryDescriptor26ktraceEmitPhysicalSegmentsEv',
  '__ZNK15IORegistryEntry14propertyExistsEPKcPK15IORegistryPlanej'],
 'com.apple.kpi.libkern':['__ZN8OSString11withCStringEPKcm','__ZN11OSMetaClassC2EPKcPKS_jPP4zoneS1_19zone_create_flags_t',
  '__ZN5OSSet9setObjectERK11OSSharedPtrIK15OSMetaClassBaseE'],
 'com.apple.kpi.private':['__ZN12IOUserClient27copyObjectForPortNameInTaskEP4taskjR11OSSharedPtrI8OSObjectE',
  '_kern_os_zfree','_task_id_token_port_name_to_task','_zalloc_flags']}
oldpseudo=r/'build/prelink/monterey-kernelmanagerd-legacy-adapter-20261022-pseudo'
pseudo=r/('build/prelink/'+name+'-pseudo')
if not pseudo.exists(): shutil.copytree(oldpseudo,pseudo)
for bundle,names in exports.items():
 for symbol in names: assert symbol in symbols,symbol
 b=pseudo/(bundle+'.kext')
 info=plistlib.loads((b/'Contents/Info.plist').read_bytes())
 p=b/'Contents/MacOS'/b.stem
 data=bytearray(p.read_bytes()); commands={}; offset=32
 for _ in range(struct.unpack_from('<I',data,16)[0]):
  cmd,size=struct.unpack_from('<II',data,offset);commands[cmd]=offset;offset+=size
 sym=commands[2];segment=commands[25];uuid=commands[27]
 symoff,count,stroff,strsize=struct.unpack_from('<4I',data,sym+8)
 assert symoff+count*16==stroff and stroff+strsize==len(data)
 strings=bytes(data[stroff:]); entries=bytearray()
 existing={}
 for i in range(count):
  index,typ,sect,desc,value=struct.unpack_from('<IBBHQ',data,symoff+i*16)
  existing[strings[index:strings.find(b'\0',index)].decode()]=typ
 for symbol in names:
  if symbol in existing:
   assert existing[symbol]==1
   continue
  entries+=struct.pack('<IBBHQ',len(strings),1,0,0,0)
  strings+=symbol.encode()+b'\0'
 before=len(data);data=data[:stroff]+entries+strings
 struct.pack_into('<4I',data,sym+8,symoff,count+len(entries)//16,stroff+len(entries),len(strings))
 for field in (32,48):
  struct.pack_into('<Q',data,segment+field,struct.unpack_from('<Q',data,segment+field)[0]+len(data)-before)
 data[uuid+8:uuid+24]=hashlib.sha256(data).digest()[:16]
 p.write_bytes(data)
args=(r/'logs/kernelcache-monterey-windowserver-framebuffer-filter-trace-20261022-command.txt').read_text().splitlines()
cache=r/('images/kernelcache-'+name)
assert not cache.exists()
args=[str(pseudo)+a[len(str(oldpseudo)):] if a.startswith(str(oldpseudo)+'/') else a for a in args]
args[3]=str(cache);args[4]=str(kernel)
driver=r/'build/monterey-iosurface-inputs-20261023/IOSurface.kext'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(driver/'Contents/MacOS/IOSurface')=='fab72eeac8aa8ba0e205b8639b9f18e7cf905c1fea650fd8b0e4794c786b6481'
args.append(str(driver))
smc_inputs=[]
if options.with_smc:
 combined=str(r/'build/obj/IOACPIFamily/IOACPIFamily.kext')
 assert args.count(combined)==1
 args[args.index(combined)]=str(r/'build/obj/IOACPIFamily-platform/RavynACPIPlatform.kext')
 args.append(str(r/'build/apple-acpi-reference/IOACPIFamily.kext'))
 smc_inputs=sorted((r/'build/apple-smc-inputs').glob('*.kext'))+[
  r/'build/acidanthera-smc-inputs/Lilu.kext',
  r/'build/acidanthera-smc-inputs/Kexts/VirtualSMC.kext']
 for bundle in smc_inputs:
  assert str(bundle) not in args
  assert (bundle/'Contents/Info.plist').is_file()
  args.append(str(bundle))
(r/('logs/kernelcache-'+name+'-command.txt')).write_text('\n'.join(args)+'\n')
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
log=r/('logs/kernelcache-'+name+'.log')
with log.open('w') as f: result=subprocess.run(args,cwd=r,env=env,stdout=f,stderr=subprocess.STDOUT)
report={'prelink_exit':result.returncode,'kernel':str(kernel),'kernel_sha256':sha(kernel),
 'driver_sha256':sha(driver/'Contents/MacOS/IOSurface'),'driver_version':'302.15',
 'graphics_sha256':sha(r/'build/obj/IOGraphics/IOGOPFramebuffer.kext/Contents/MacOS/IOGOPFramebuffer'),
 'implemented_exports':exports,'native_runtime':'UNTESTED'}
report['smc_inputs']=[{'path':str(bundle),'version':plistlib.loads((bundle/'Contents/Info.plist').read_bytes())['CFBundleVersion'],
 'binary_sha256':sha(bundle/'Contents/MacOS'/plistlib.loads((bundle/'Contents/Info.plist').read_bytes())['CFBundleExecutable'])} for bundle in smc_inputs]
if result.returncode==0:
 data=cache.read_bytes();assert data[:8]==b'compnull' and data[384:388]==bytes.fromhex('cffaedfe')
 assert len(data)==384+struct.unpack_from('>I',data,12)[0] and 'Finished!' in log.read_text()
 fat=cache.with_name(cache.name+'-fat')
 fat.write_bytes(struct.pack('>7I',0xcafebabe,1,0x1000007,3,28,len(data),0)+data)
 report.update(cache=str(fat),cache_sha256=sha(fat),cache_bytes=fat.stat().st_size)
for base in (r,w):
 (base/('logs/'+name+'-prelink.json')).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
if result.returncode: print('\n'.join(log.read_text().splitlines()[-32:]))
raise SystemExit(result.returncode)
