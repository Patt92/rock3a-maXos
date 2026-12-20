from pathlib import Path
import hashlib,json,plistlib,shutil,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
ipsw=r/'tools/vendor/ipsw-3.1.724/ipsw'
original=r/'build/monterey-windowserver-analysis/WindowServer.x86_64'
unsigned=r/'build/windowserver-software-launcher-20261024'
ent=r/'build/WindowServer-original-entitlements-20261024.plist'
data=subprocess.run([str(ipsw),'--no-color','macho','info',str(original),'--ent'],check=True,capture_output=True).stdout
rights=plistlib.loads(data);assert rights.get('com.apple.hid.system.server-access') is True
ent.write_bytes(plistlib.dumps(rights))
signed=r/'build/windowserver-software-launcher-entitled-20261024';assert not signed.exists()
cmd=[str(ipsw),'--no-color','macho','sign','--ad-hoc','--id','org.ravynos.WindowServer.SoftwareDisplay','--ent',str(ent),'--output',str(signed),str(unsigned)]
result=subprocess.run(cmd,check=True,capture_output=True,text=True)
check=subprocess.run([str(ipsw),'--no-color','macho','info',str(signed),'--ent'],check=True,capture_output=True).stdout
assert plistlib.loads(check)==rights
report={'command':cmd,'original_apple_executable_sha256':hashlib.sha256(original.read_bytes()).hexdigest(),'unsigned_launcher_sha256':hashlib.sha256(unsigned.read_bytes()).hexdigest(),'signed_launcher_sha256':hashlib.sha256(signed.read_bytes()).hexdigest(),'entitlements_sha256':hashlib.sha256(ent.read_bytes()).hexdigest(),'entitlements_count':len(rights),'identifier':'org.ravynos.WindowServer.SoftwareDisplay','adhoc':True,'reason':'Give the replacement server launcher the same declared per-process capabilities required by IOHID/WindowServer; keep actual driver entitlement checks and the named sandbox intact. No Apple certificate or global entitlement bypass.','runtime':'UNTESTED'}
for p in [signed,ent]:shutil.copy2(p,w/'build'/p.name)
for base in [r,w]:(base/'logs/software-windowserver-launcher-entitled-20261024.json').write_text(json.dumps(report,indent=2)+'\n')
shutil.copy2(w/'tools/sign-software-windowserver-launcher-20261024.py',r/'tools/sign-software-windowserver-launcher-20261024.py')
print(json.dumps(report,indent=2))
