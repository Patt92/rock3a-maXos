from pathlib import Path
import plistlib,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
bundle=r/'build/efi-runtime-match-inputs-20261025/RavynEFIRuntimeMatch.kext';p=bundle/'Contents/Info.plist';p.parent.mkdir(parents=True,exist_ok=True)
info={'CFBundleIdentifier':'com.ravynos.driver.EFIRuntimeMatch','CFBundleVersion':'1','CFBundlePackageType':'KEXT','OSBundleRequired':'Root','OSBundleLibraries':{'com.apple.driver.AppleEFIRuntime':'2.1'},'IOKitPersonalities':{'ravynOS EFI Runtime on actual ACPI platform':{'CFBundleIdentifier':'com.apple.driver.AppleEFIRuntime','IOClass':'AppleEFIRuntime','IOMatchCategory':'AppleEFIRuntime','IOProviderClass':'ACPIPlatformExpert'}}}
data=plistlib.dumps(info);assert not p.exists() or p.read_bytes()==data;p.write_bytes(data)
report={'personality_path':str(p),'sha256':hashlib.sha256(data).hexdigest(),'provider':'Actual source-tree ACPIPlatformExpert, not renamed as AppleACPIPlatformExpert.','driver':'Original authenticated Catalina AppleEFIRuntime2.1, unchanged; original AppleEFINVRAM2.1 remains matched on the runtime service.','contract_evidence':'logs/AppleEFIRuntime-start-20261025.asm: after IOService::start(provider), start uses only global DeviceTree/EFI tables and standard IORegistry/IOService methods. No AppleACPIPlatformExpert-specific field/virtual-call contract. Original ACPI resource gate is replaced by binding to the actual registered provider.','runtime':'UNTESTED'}
for base in (r,w):(base/'logs/efi-runtime-provider-match-20261025.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
