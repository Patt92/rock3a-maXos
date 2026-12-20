from pathlib import Path
import plistlib,subprocess
r=Path('/mnt/build/ravynOS/arm64');p=plistlib.loads((r/'build/bigsur-launchd-config/System/Library/xpc/launchd.plist').read_bytes());d=p['LaunchDaemons'];print(type(d));print(str(d)[:1800])
subprocess.run(['7z','x','-y','-o'+str(r/'build/bigsur-launchd-probe'),str(r/'downloads/bigsur-11.6-20G165/BaseSystem.dmg'),'System/Library/LaunchDaemons/com.apple.taskgated.plist','usr/libexec/taskgated'],check=True,stdout=subprocess.DEVNULL)
print(plistlib.loads((r/'build/bigsur-launchd-probe/System/Library/LaunchDaemons/com.apple.taskgated.plist').read_bytes()))