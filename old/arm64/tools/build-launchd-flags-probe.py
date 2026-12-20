from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS/arm64');img=r/'images/bigsur-launchd-jobs-04.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-launchd-jobs-03.hfs',img)
p=r/'build/bigsur-launchd-probe/rc.server-flags';p.write_text('''#!/bin/bash
/bin/bash -c '/bin/sleep 3; printf "RAVYN-XPC-ENV flags=%s null=%s unavailable=%s xbs=%s\\n" "$XPC_FLAGS" "$XPC_NULL_BOOTSTRAP" "$XPC_SERVICES_UNAVAILABLE" "$XBS_IS_CHROOTED"; /bin/ls -ld /AppleInternal/XBS/.isChrooted /System/Library/LaunchDaemons /Library/LaunchDaemons; unset XPC_FLAGS XPC_NULL_BOOTSTRAP XPC_SERVICES_UNAVAILABLE XBS_IS_CHROOTED; /bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-probe.plist; printf "RAVYN-BOOTSTRAP-CLEAN-STATUS=%s\\n" "$?"; /bin/sleep 2; /bin/launchctl print system' >/dev/console 2>&1 &
exit 0
''');t=str(r/'build/libdmg-hfsplus/hfs/hfsplus');subprocess.run([t,str(img),'rm','/private/etc/rc.server'],check=True);subprocess.run([t,str(img),'add',str(p),'/private/etc/rc.server'],check=True);subprocess.run([t,str(img),'chmod','755','/private/etc/rc.server'],check=True)