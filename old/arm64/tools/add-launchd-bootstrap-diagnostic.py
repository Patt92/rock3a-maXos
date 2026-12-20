from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS/arm64');img=r/'images/bigsur-launchd-jobs-03.hfs';assert not img.exists();shutil.copyfile(r/'images/bigsur-launchd-jobs-02.hfs',img)
p=r/'build/bigsur-launchd-probe/rc.server';p.write_text('''#!/bin/bash
/bin/bash -c '/bin/sleep 3; printf "RAVYN-BOOTSTRAP-START\\n"; /bin/launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-probe.plist; printf "RAVYN-BOOTSTRAP-STATUS=%s\\n" "$?"; /bin/sleep 2; /bin/launchctl print system/org.ravyn.arm64-probe; /bin/launchctl print system' >/dev/console 2>&1 &
exit 0
''');tool=str(r/'build/libdmg-hfsplus/hfs/hfsplus');subprocess.run([tool,str(img),'add',str(p),'/private/etc/rc.server'],check=True);subprocess.run([tool,str(img),'chmod','755','/private/etc/rc.server'],check=True)