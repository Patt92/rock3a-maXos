from pathlib import Path
import ast,json,shutil
w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');r=Path('/mnt/build/ravynOS')
name='monterey-keystore-single-storage-20261024-aa'
source=w/'tools/install-monterey-bluetooth-controller-20261024-z.py'
dest=w/('tools/install-'+name+'.py')
text=source.read_text().replace('monterey-bluetooth-controller-20261024-z',name)
text=text.replace("commands.insert(0, '/usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0')\ncommands.insert(1, '/usr/bin/pmset -g custom')\n",'')
ast.parse(text);dest.write_text(text);shutil.copy2(dest,r/'tools'/dest.name)
queue=[
 {'id':'native_power_aa','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-aa.log 2>&1 & /bin/echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0; /bin/echo PMSET_EXIT=$?; /usr/bin/pmset -g assertions'},
 {'id':'keystore_registry_aa','command':'/usr/sbin/ioreg -r -c AppleKeyStore -l; /usr/sbin/ioreg -r -c RavynAHCIPort -l; /usr/sbin/ioreg -r -c IOBluetoothHCIController -l; /sbin/mount'},
 {'id':'native_der_aa','command':'ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk \'/^[[:space:]]*pid = / {print $3; exit}\'); /usr/sbin/sysctl hw.optional.avx1_0 hw.optional.avx2_0; /cores/codesign-der-probe-bool "$ws"'},
 {'id':'native_secd_aa','command':'/bin/launchctl kickstart -p user/0/com.apple.secd; /bin/launchctl print user/0/com.apple.secd; /bin/launchctl print system/com.apple.securityd; /bin/ls -ld /Library/Keychains /var/root/Library /var/root/Library/Keychains'},
 {'id':'keychain_logs_aa','command':'/usr/bin/log show --last 4m --style compact --predicate \'process == "secd" OR process == "bluetoothd" OR process == "securityd"\' > /cores/keystore-services-aa.log 2>&1 & /bin/echo LOG_PID=$!'},
 {'id':'native_gui_state_aa','command':'/bin/launchctl print system/com.apple.WindowServer; /bin/launchctl print system/com.apple.loginwindow; /bin/launchctl print system/com.apple.bluetoothd; /bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "WindowServer|loginwindow|Language Chooser|Setup Assistant|bluetoothd|secd"'}]
(w/'build'/(name+'-commands.json')).write_text(json.dumps(queue,indent=2)+'\n')
for base in (r,w):
 report=base/'logs'/(name+'-vm.json')
 if report.exists():
  data=json.loads(report.read_text());data['experiment']='Fresh COW of cleanly halted Z. Original Catalina AppleKeyStore closure with exactly one existing source IOStorageFamily2.1. Verify SATA root attachment, actual AppleKeyStore service, secd/keychain behavior and genuine Language Chooser progress. AVX enabled; four vCPUs; no driver binary or plist edits.';report.write_text(json.dumps(data,indent=2)+'\n')
print('Staged minimal native AppleKeyStore test')
