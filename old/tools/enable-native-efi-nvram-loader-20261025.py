from pathlib import Path
import hashlib,json,subprocess,os,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');src=r/'src/efiloader';root='MdeModulePkg/Application/Loader/'
files=[root+'config.c',root+'config.h',root+'loader.c'];before=r/'build/efi-native-nvram-before-20261025';assert not before.exists();before.mkdir()
for f in files:
 p=before/f;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((src/f).read_bytes())
p=src/files[0];s=p.read_text();needle='    .BootUUID        = "",';assert s.count(needle)==1;s=s.replace(needle,needle+'\n    .NativeEFINVRAM  = FALSE,')
needle='    } else if(!isString && KeyMatch(key, keyLen, "csr-active-config")) {';assert s.count(needle)==1
s=s.replace(needle,'''    } else if(!isString && KeyMatch(key, keyLen, "native-efi-nvram")) {
        if(valLen == 1 && (val[0] == '0' || val[0] == '1'))
            gBootConfig.NativeEFINVRAM = (val[0] == '1');
'''+needle);p.write_text(s)
p=src/files[1];s=p.read_text();needle='    UINT32  CsrActiveConfig;';assert s.count(needle)==1;s=s.replace(needle,'    BOOLEAN NativeEFINVRAM;    // "native-efi-nvram" 0/1: genuine EFI driver owns /options\n'+needle);p.write_text(s)
p=src/files[2];s=p.read_text();old='''    FdtCreateNode(DTB, "/", "options"); /* IODTPlane:/options */
    FdtSetStringProperty(DTB, "/options", "boot-args", "keepsyms=1");
    val = 0;
    FdtSetProperty(DTB, "/options", "csr-active-config", &val, 4);''';assert s.count(old)==1
new='''    /* AppleEFINVRAM creates /options itself and refuses an existing raw node.
     * Legacy profiles retain their original boot-property-only node. */
    if(!gBootConfig.NativeEFINVRAM) {
        FdtCreateNode(DTB, "/", "options"); /* IODTPlane:/options */
        FdtSetStringProperty(DTB, "/options", "boot-args", "keepsyms=1");
        val = 0;
        FdtSetProperty(DTB, "/options", "csr-active-config", &val, 4);
    }''';s=s.replace(old,new)
old='        FdtSetProperty(DTB, "/options", "platform-uuid", SystemUUID, sizeof(SystemUUID));';assert s.count(old)==1;s=s.replace(old,'        if(!gBootConfig.NativeEFINVRAM)\n    '+old);p.write_text(s)
parts=[]
for f in files:
 result=subprocess.run(['diff','-u','--label','a/'+f,'--label','b/'+f,str(before/f),str(src/f)],capture_output=True,text=True);assert result.returncode==1;parts.append(result.stdout)
patch=''.join(parts)
report={'reason':'Genuine AppleEFIRuntime now attaches through real ACPI provider. Exact AppleEFINVRAM::start disassembly refuses pre-existing /options (offset1a63 ->1b98 failure). Loader creates a generic read-only options node. New explicit boot mode leaves ownership to genuine AppleEFINVRAM; default legacy behavior unchanged. No synthetic language property.','files':{f:{'before_sha256':hashlib.sha256((before/f).read_bytes()).hexdigest(),'after_sha256':hashlib.sha256((src/f).read_bytes()).hexdigest()} for f in files},'patch_sha256':hashlib.sha256(patch.encode()).hexdigest(),'native_runtime':'UNTESTED'}
for base in (r,w):(base/'patches/efi-native-nvram-20261025.patch').write_text(patch)
env=os.environ.copy();env['SDK']=str(r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk')
with (r/'logs/efi-native-nvram-loader-build-20261025.log').open('w') as log:result=subprocess.run(['bash','./buildloader.sh'],cwd=src,env=env,stdout=log,stderr=subprocess.STDOUT)
report['build_exit']=result.returncode
if result.returncode==0:
 output=r/'build/native-efi-nvram-BOOTX64-20261025.EFI';assert not output.exists();shutil.copy2(src/'Build/EmulatorX64/DEBUG_GCC5/X64/loader.efi',output);report.update(loader=str(output),loader_sha256=hashlib.sha256(output.read_bytes()).hexdigest())
for base in (r,w):(base/'logs/efi-native-nvram-loader-20261025.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2));raise SystemExit(result.returncode)
