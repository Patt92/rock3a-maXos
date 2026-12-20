from pathlib import Path
import json,shutil,struct,hashlib,plistlib,subprocess,os
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');name='monterey-corecrypto21-base-20261026'
a=(r/'logs/kernelcache-monterey-amfi-keystore-base-20261026-command.txt').read_text().splitlines();old=Path(a[7]).parent;pseudo=r/'build/prelink/monterey-corecrypto21-20261026-pseudo';assert not pseudo.exists();shutil.copytree(old,pseudo)
identifier='com.ravynos.kpi.crypto21';bridge=pseudo/(identifier+'.kext');shutil.copytree(pseudo/'com.apple.kpi.private.kext',bridge)
oldbinary=bridge/'Contents/MacOS/com.apple.kpi.private';binary=oldbinary.with_name(identifier);oldbinary.rename(binary);data=bytearray(binary.read_bytes());off=32;cmds={}
for _ in range(struct.unpack_from('<I',data,16)[0]):
 c,size=struct.unpack_from('<II',data,off);cmds[c]=off;off+=size
sym,seg,uid=cmds[2],cmds[25],cmds[27];syoff,count,st,sz=struct.unpack_from('<4I',data,sym+8);assert syoff+16*count==st and st+sz==len(data);matches=[]
for i in range(count):
 e=syoff+16*i;idx=struct.unpack_from('<I',data,e)[0];end=data.find(0,st+idx);symbol=bytes(data[st+idx:end]).decode()
 if symbol=='_register_crypto_functions':matches.append(e)
assert len(matches)==1;e=matches[0];assert data[e+4]==1 and struct.unpack_from('<Q',data,e+8)[0]==0
target=b'_register_crypto_functions_v21\0';data[e+4]=0x0b;struct.pack_into('<Q',data,e+8,sz);data+=target;struct.pack_into('<I',data,sym+20,sz+len(target))
for field in [32,48]:struct.pack_into('<Q',data,seg+field,struct.unpack_from('<Q',data,seg+field)[0]+len(target))
data[uid+8:uid+24]=hashlib.sha256(data).digest()[:16];binary.write_bytes(data)
p=bridge/'Contents/Info.plist';info=plistlib.loads(p.read_bytes());info.update(CFBundleIdentifier=identifier,CFBundleExecutable=identifier,CFBundleName='Ravyn Monterey crypto registration interface',CFBundleGetInfoString='Typed40-field crypto registration bridge on Darwin19',CFBundleVersion='21.0.0',CFBundleShortVersionString='21.0.0');p.write_bytes(plistlib.dumps(info))
inputs=r/'build/monterey-corecrypto21-inputs-20261026/corecrypto.kext';(inputs/'Contents/MacOS').mkdir(parents=True)
source=r/'build/monterey-keystore-audit-20261026-an/corecrypto-x86_64';assert hashlib.sha256(source.read_bytes()).hexdigest()=='3d5a426f876873a35474cb19960e6c04ec3397d3715d44f942887d2ea5525324';shutil.copy2(source,inputs/'Contents/MacOS/corecrypto')
original=plistlib.loads((r/'build/monterey-corecrypto-info-20261026-an-analysis-20261023/corecrypto-info-20261026-an').read_bytes());info=dict(original);info['OSBundleLibraries']=dict(original['OSBundleLibraries']);assert info['OSBundleLibraries'].pop('com.apple.kpi.private')=='11.2';info['OSBundleLibraries'][identifier]='21.0.0';(inputs/'Contents/Info.plist').write_bytes(plistlib.dumps(info))
for i in range(7,len(a)):
 b=Path(a[i]);meta=plistlib.loads((b/'Contents/Info.plist').read_bytes())
 if b.is_relative_to(old):a[i]=str(pseudo/b.relative_to(old))
 if meta['CFBundleIdentifier']=='com.apple.kec.corecrypto':a[i]=str(inputs)
a.append(str(bridge));a[5]=str(r/'images'/('kernelcache-'+name));a[6]=str(r/'build'/('kernel-'+name));(r/'logs'/('kernelcache-'+name+'-command.txt')).write_text('\n'.join(a)+'\n')
rep={'original_executable_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'executable_changed':False,'metadata_change':'Only corecrypto OSBundleLibraries private dependency replaced by explicit generated crypto21 typed registration interface. Other Apple Info keys preserved.','original_info_sha256':'d306b28a61ef83f5cd038f8cbd7fd43139c9b7628fb7f9343f1de62a29158e90','adapted_info_sha256':hashlib.sha256((inputs/'Contents/Info.plist').read_bytes()).hexdigest(),'alias':'_register_crypto_functions -> _register_crypto_functions_v21; N_INDR in unique direct KPI interface; original other providers unchanged.','modern_layout':'40 typed fields from public XNU8020; seven removed old fields unavailable; no in-tree consumers found. Legacy registration unchanged.','prng_audit':'Original modern start provides six callbacks; firstfive remain exact legacy function types and all nonnull. Kernel copies onlyfive and retains opaque context, never reads modern internals.','native':'UNTESTED; genuine FIPS startup selftests must run without disabling them.'}
for base in (r,w):(base/'logs/corecrypto21-inputs-20261026.json').write_text(json.dumps(rep,indent=2)+'\n')
print(json.dumps(rep,indent=2))
