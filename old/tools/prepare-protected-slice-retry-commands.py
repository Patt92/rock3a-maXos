from pathlib import Path
import json
r=Path('/mnt/build/ravynOS')
mount='for d in /dev/disk0 /dev/disk1 /dev/disk2 /dev/disk3; do if /sbin/mount_msdos -o rdonly "$d" /cores >/dev/null 2>&1; then if [ -f /cores/task-read-probe ] && [ -f /cores/dispatch-mach-probe ]; then /sbin/umount /cores && /sbin/mount_msdos "$d" /cores && /bin/echo UTILITY_MEDIA=$d; break; fi; /sbin/umount /cores; fi; done'
commands=['/usr/sbin/sysctl -w kern.coredump=0',mount,'/cores/task-read-probe; /bin/echo TASKREAD_PROBE_EXIT=$?','/cores/dispatch-mach-probe; /bin/echo DISPATCH_PROBE_EXIT=$?','/cores/service-observer /cores/observe.txt; /bin/echo OBSERVER_SPAWN_EXIT=$?','exit']
(r/'logs/monterey-protected-slice-retry-commands.json').write_text(json.dumps(commands,indent=2)+'\n')
