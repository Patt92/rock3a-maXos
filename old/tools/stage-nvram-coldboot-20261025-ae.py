from pathlib import Path
import ast,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');name='monterey-native-efi-nvram-20261025-ae'
s=(w/('tools/install-'+name+'.py')).read_text();lines=s.splitlines();indexes=[i for i,line in enumerate(lines) if line.startswith('commands = ')];assert len(indexes)==1
prepare=[
 '/bin/echo NVRAM_COLD_READ_WITHOUT_WRITE; /usr/sbin/nvram prev-lang:kbd',
 'if /bin/ps -axo comm | /usr/bin/grep -qx /System/Library/CoreServices/logind; then /bin/echo REFUSED_LIVE_LOGIND; exit 1; fi',
 '/usr/bin/stat -f "BOOT_MARKER_BEFORE %N inode=%i bytes=%z mtime=%m owner=%u:%g" /private/var/run/com.apple.logind.didRunThisBoot',
 'p=/private/var/run/com.apple.logind.didRunThisBoot; test -f "$p" && test ! -L "$p" && test "$(/usr/bin/stat -f %z "$p")" = 0 && /bin/rm "$p" && /bin/echo LOGIND_STALE_BOOT_MARKER_REMOVED',
 '/usr/sbin/sysctl kern.bootsessionuuid kern.boottime',
 '/bin/cat /System/Library/LaunchDaemons/com.apple.bsd.dirhelper.plist'
]
lines[indexes[0]]='commands = '+repr(prepare)+' + commands';s='\n'.join(lines)+'\n'
s=s.replace('for c in commands: command(c,60)','for c in commands:\n if command(c,90):raise RuntimeError("cold boot preparation failed: "+c[:100])')
ast.parse(s);p=Path('tools/install-'+name+'-cold.py');(w/p).write_text(s);shutil.copy2(w/p,r/p)
queue=[
 {'id':'power_native_ae_cold','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-ae-cold.log 2>&1 & /bin/echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},
 {'id':'nvram_persistence_native_ae_cold','command':'/usr/sbin/nvram prev-lang:kbd; /usr/sbin/sysctl kern.bootsessionuuid hw.optional.avx1_0 hw.optional.avx2_0'},
 {'id':'session_log_launch_ae_cold','command':'/usr/bin/log show --last 2m --style compact --predicate \'process == "logind" OR process == "loginwindow"\' > /cores/session-firstboot-ae-cold.log 2>&1 & /bin/echo LOG_PID=$!'},
 {'id':'session_initial_state_ae_cold','command':'/bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "Chooser|Setup Assistant|loginwindow|WindowServer|logind"; /bin/ls -l /var/run/com.apple.logind.didRunThisBoot'}
]
(w/('build/'+name+'-cold-commands.json')).write_text(json.dumps(queue,indent=2)+'\n')
print('Staged cold persistence read, guarded stale-marker cleanup, and native session test')
