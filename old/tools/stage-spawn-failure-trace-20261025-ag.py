from pathlib import Path
import ast,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');name='monterey-spawn-failure-trace-20261025-ag'
s=(w/'tools/install-monterey-native-efi-nvram-20261025-ae.py').read_text()
old="command('/sbin/fsck -fy',180); command('mount -uw /');"
assert s.count(old)==1
s=s.replace(old,"if command('/sbin/fsck -fy',180):\n if command('/sbin/fsck -fy',180):raise RuntimeError('HFS repair did not converge')\nif command('mount -uw /'):raise RuntimeError('root writable mount failed')\n")
s=s.replace("\n command('ls -ld","\ncommand('ls -ld")
lines=s.splitlines();ix=[i for i,x in enumerate(lines) if x.startswith('commands = ')];assert len(ix)==1
prep=[
 '/usr/sbin/nvram "prev-lang:kbd=en-US:0" && /usr/sbin/nvram "IONVRAM-SYNCNOW-PROPERTY=IONVRAM-SYNCNOW-PROPERTY" && /usr/sbin/nvram prev-lang:kbd',
 'if /bin/ps -axo comm | /usr/bin/grep -qx /System/Library/CoreServices/logind; then echo REFUSED_LIVE_LOGIND; exit 1; fi',
 'p=/private/var/run/com.apple.logind.didRunThisBoot; test -f "$p" && test ! -L "$p" && test "$(/usr/bin/stat -f %z "$p")" = 0 && /bin/rm "$p" && echo LOGIND_STALE_BOOT_MARKER_REMOVED',
 '/usr/sbin/ioreg -r -c IOHDIXController -l',
 '/usr/sbin/sysctl kern.bootargs kern.safeboot hw.optional.avx1_0 hw.optional.avx2_0'
]
lines[ix[0]]='commands = '+repr(prep)+' + commands';s='\n'.join(lines)+'\n';s=s.replace('for c in commands: command(c,60)','for c in commands:\n if command(c,90):raise RuntimeError("preflight failed: "+c[:100])');ast.parse(s)
p=Path('tools/install-'+name+'.py');(w/p).write_text(s);shutil.copy2(w/p,r/p)
queue=[{'id':'power_ag','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-ag.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},{'id':'session_state_ag','command':'/bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "Setup Assistant|loginwindow|WindowServer|logind"'}]
(w/('build/'+name+'-commands.json')).write_text(json.dumps(queue,indent=2)+'\n')
p=Path('logs/'+name+'-vm.json');v=json.loads((w/p).read_text());v['experiment']='COW child of stopped panicked AF. Require genuine HFS fsck before writable mount. Bounded opt-in kernel spawn/port failure-site trace, unchanged policy. Original Monterey DiskImages backend retained. Real EFI language commit and guarded stale marker removal before logind. No PID1 debugger. AVX enabled.'
for base in (r,w):(base/p).write_text(json.dumps(v,indent=2)+'\n')
print('AG HFS recovery and bounded native kernel trace staged')
