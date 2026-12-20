from pathlib import Path
import hashlib,json,plistlib,struct,subprocess,time
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
disk=w/'vmware/monterey-actual-root-cachepath/monterey-root-monterey-loginwindow-user501-20261022-g.vmdk'
dev='/dev/nbd14';out=r/'build/monterey-diskimages-inputs-20261025'
assert not Path('/sys/block/nbd14/pid').exists()
out.mkdir(exist_ok=False)
paths=['IOHDIXController.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesKernelBacked.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesRAMBackingStore.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesReadWriteDiskImage.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesFileBackingStore.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesUDIFDiskImage.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesSparseDiskImage.kext','IOHDIXController.kext/Contents/PlugIns/AppleDiskImagesCryptoEncoding.kext','AppleDiskImages2.kext']
before=(disk.stat().st_size,disk.stat().st_mtime_ns)
def run(*args):
 p=subprocess.run(list(map(str,args)),capture_output=True)
 if p.returncode:raise RuntimeError(str(args)+'\n'+p.stderr.decode(errors='replace'))
 return p.stdout
run('qemu-nbd','--read-only','--connect='+dev,disk)
records=[]
try:
 for _ in range(100):
  if Path(dev+'p1').exists():break
  time.sleep(.1)
 assert Path('/sys/block/nbd14/ro').read_text().strip()=='1'
 for path in paths:
  prefix='MontereyLab/System/Library/Extensions/'+path+'/'
  info_data=run('7z','x','-so',dev+'p1',prefix+'Contents/Info.plist')
  info=plistlib.loads(info_data);name=Path(path).name;bundle=out/name
  assert bundle.stem==info['CFBundleExecutable']
  record={'archive_path':prefix,'identifier':info['CFBundleIdentifier'],'version':info['CFBundleVersion'],'dependencies':info.get('OSBundleLibraries',{}),'files':{}}
  for relative,data in [('Contents/Info.plist',info_data),('Contents/MacOS/'+info['CFBundleExecutable'],run('7z','x','-so',dev+'p1',prefix+'Contents/MacOS/'+info['CFBundleExecutable']))]:
   original=hashlib.sha256(data).hexdigest()
   if data[:4]==bytes.fromhex('cafebabe'):
    slices=[]
    for i in range(struct.unpack_from('>I',data,4)[0]):
     cpu,sub,offset,size,align=struct.unpack_from('>5I',data,8+20*i)
     if cpu==0x1000007:assert offset+size<=len(data);slices.append(data[offset:offset+size])
    assert len(slices)==1;data=slices[0]
   dest=bundle/relative;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
   record['files'][relative]={'original_sha256':original,'link_sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
  records.append(record);print(record['identifier'],record['version'],flush=True)
 assert before==(disk.stat().st_size,disk.stat().st_mtime_ns)
 report={'source_root':str(disk),'read_only':True,'unchanged_source_stat':True,'records':records,'native_runtime':'UNTESTED'}
 for base in (r,w):(base/'logs/monterey-diskimages-extraction-20261025.json').write_text(json.dumps(report,indent=2)+'\n')
finally:run('qemu-nbd','--disconnect',dev)
