from pathlib import Path
import json
w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
q=[
 {'id':'af_nvram_first_clone_commit','command':'/usr/sbin/nvram "prev-lang:kbd=en-US:0" && /usr/sbin/nvram "IONVRAM-SYNCNOW-PROPERTY=IONVRAM-SYNCNOW-PROPERTY" && /usr/sbin/nvram prev-lang:kbd'},
 {'id':'af_preboot_stale_marker','command':'if /bin/ps -axo comm | /usr/bin/grep -qx /System/Library/CoreServices/logind; then echo REFUSED_LIVE_LOGIND; exit 1; fi; p=/private/var/run/com.apple.logind.didRunThisBoot; test -f "$p" && test ! -L "$p" && test "$(/usr/bin/stat -f %z "$p")" = 0 && /bin/rm "$p" && echo LOGIND_STALE_BOOT_MARKER_REMOVED'},
 {'id':'af_diskimages_native_service','command':'/usr/sbin/ioreg -r -c IOHDIXController -l'},
 {'id':'af_native_ramdisk_attach','command':'/usr/sbin/hdik -nomount ram://32768 > /cores/ramdisk-attach-af.out 2>&1; r=$?; /bin/cat /cores/ramdisk-attach-af.out; echo NATIVE_RAMDISK_ATTACH_EXIT=$r; exit $r'}
]
(w/'build/monterey-diskimages-setup-20261025-af-recover-commands.json').write_text(json.dumps(q,indent=2)+'\n')
