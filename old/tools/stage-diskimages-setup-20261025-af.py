from pathlib import Path
import ast,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');name='monterey-diskimages-setup-20261025-af'
s=(w/'tools/install-monterey-native-efi-nvram-20261025-ae.py').read_text()
lines=s.splitlines();indexes=[i for i,x in enumerate(lines) if x.startswith('commands = ')];assert len(indexes)==1
prepare=[
 '/bin/echo INHERITED_PERSISTENT_NVRAM; /usr/sbin/nvram prev-lang:kbd',
 'if /bin/ps -axo comm | /usr/bin/grep -qx /System/Library/CoreServices/logind; then echo REFUSED_LIVE_LOGIND; exit 1; fi',
 '/usr/bin/stat -f "STALE_MARKER %N inode=%i bytes=%z mtime=%m owner=%u:%g" /private/var/run/com.apple.logind.didRunThisBoot',
 'p=/private/var/run/com.apple.logind.didRunThisBoot; test -f "$p" && test ! -L "$p" && test "$(/usr/bin/stat -f %z "$p")" = 0 && /bin/rm "$p" && echo LOGIND_STALE_BOOT_MARKER_REMOVED',
 '/usr/sbin/ioreg -r -c IOHDIXController -l',
 '/usr/sbin/hdik -nomount ram://32768 > /cores/ramdisk-attach-af.out 2>&1; r=$?; /bin/cat /cores/ramdisk-attach-af.out; echo NATIVE_RAMDISK_ATTACH_EXIT=$r; exit $r'
]
lines[indexes[0]]='commands = '+repr(prepare)+' + commands';s='\n'.join(lines)+'\n'
s=s.replace('for c in commands: command(c,60)','for c in commands:\n if command(c,90):raise RuntimeError("native preflight failed: "+c[:100])')
ast.parse(s);p=Path('tools/install-'+name+'.py');assert (w/p).is_file();(w/p).write_text(s);shutil.copy2(w/p,r/p)
queue=[
 {'id':'power_af','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-af.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},
 {'id':'native_features_af','command':'/usr/sbin/sysctl kern.bootsessionuuid hw.optional.avx1_0 hw.optional.avx2_0; /usr/sbin/nvram prev-lang:kbd'},
 {'id':'setup_state_af','command':'/bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "Chooser|Setup Assistant|loginwindow|WindowServer|logind"'}
]
(w/('build/'+name+'-commands.json')).write_text(json.dumps(queue,indent=2)+'\n')
p=Path('logs/'+name+'-vm.json');report=json.loads((w/p).read_text());report['experiment']='Original Monterey IOHDIXController493 with genuine RAM/KernelBacked/ReadWrite/File/UDIF/Sparse/Crypto plugins, native EFI NVRAM inherited from proven committed AE cold boot, guarded pre-multiuser stale logind marker cleanup. Single-user 16MiB native hdik attachment must succeed before multiuser. Native AVX1/2 enabled, unchanged kernel and loader. No Apple binary edits; no setup-completion flag.'
for base in (r,w):(base/p).write_text(json.dumps(report,indent=2)+'\n')
print('AF native RAM-disk preflight and genuine setup startup staged')
