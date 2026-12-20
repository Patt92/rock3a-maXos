from pathlib import Path
import ast,base64,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
name='monterey-native-nvram-hfs-layout-20261025-ac';old='monterey-pid-for-task-name-20261024-ab'
original=(w/('tools/install-'+old+'.py')).read_text().replace(old,name)
script=(w/'tools/migrate-hfs-private-layout-20261025.sh').read_bytes();encoded=base64.b64encode(script).decode()
commands=['/usr/sbin/ioreg -r -c AppleEFIRuntime -l','/usr/sbin/ioreg -r -c AppleEFINVRAM -l','/usr/sbin/nvram "prev-lang:kbd=en-US:0"; /bin/echo NVRAM_SET_EXIT=$?; /usr/sbin/nvram prev-lang:kbd; /bin/echo NVRAM_READ_EXIT=$?',': > /tmp/ravyn-private-layout.b64']
for i in range(0,len(encoded),400):commands.append("printf '%s' '"+encoded[i:i+400]+"' >> /tmp/ravyn-private-layout.b64")
commands+=['/usr/bin/base64 -D /tmp/ravyn-private-layout.b64 > /cores/migrate-hfs-private-layout-20261025.sh','/usr/bin/shasum -a 256 /cores/migrate-hfs-private-layout-20261025.sh','/bin/sh /cores/migrate-hfs-private-layout-20261025.sh','/cores/native-home-path-probe','/bin/sync; /bin/echo RAVYN_AC_LAYOUT_SYNC_OK']
a=original.index('commands=[');b=original.index('for c in commands: command(c,60)',a)+len('for c in commands: command(c,60)')
text=original[:a]+'commands='+repr(commands)+'\nfor c in commands:\n if command(c,90):raise RuntimeError("native preparation failed: "+c[:100])'+original[b:]
assert text.count("stream.write(b'exit\\r')")==1
text=text.replace("stream.write(b'exit\\r')","stream.write(b'/sbin/shutdown -h now\\r')")
ast.parse(text)
p=Path('tools/install-'+name+'-migrate.py');(w/p).write_text(text);shutil.copy2(w/p,r/p)
# Second boot uses the normal installer, with no migration or NVRAM mutation.
p=Path('tools/install-'+name+'.py');(w/p).write_text(original);shutil.copy2(w/p,r/p)
queue=[
 {'id':'native_power_ac','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-ac.log 2>&1 & /bin/echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0; /bin/echo PMSET_EXIT=$?'},
 {'id':'native_path_ac','command':'/cores/native-home-path-probe; /bin/ls -ldOe /private /System/Volumes/Data/private; /usr/sbin/nvram prev-lang:kbd; /usr/sbin/ioreg -r -d 1 -c AppleEFINVRAM'},
 {'id':'native_pid_ac','command':'/cores/pid-for-task-native-probe'},
 {'id':'native_secd_ac','command':'/bin/launchctl kickstart -p user/0/com.apple.secd; /bin/launchctl print user/0/com.apple.secd | /usr/bin/head -45; /usr/bin/security show-keychain-info /Library/Keychains/System.keychain'},
 {'id':'secd_log_launch_ac','command':'/usr/bin/log show --last 3m --style compact --predicate \'process == "secd" OR (eventMessage CONTAINS "Sandbox:" AND eventMessage CONTAINS "secd") OR (process == "loginwindow" AND eventMessage CONTAINS[c] "language")\' > /cores/secd-path-test-ac.log 2>&1 & /bin/echo LOG_PID=$!'}
]
(w/('build/'+name+'-commands.json')).write_text(json.dumps(queue,indent=2)+'\n')
for base in (r,w):
 p=base/('logs/'+name+'-vm.json')
 if p.exists():
  d=json.loads(p.read_text());d['experiment']='Fresh COW of cleanly halted AB. Add original Catalina AppleEFIRuntime2.1/AppleEFINVRAM2.1. First single-user boot verifies real NVRAM write, migrates private from staged Data to canonical root with inode/flags preserved and reverse Data alias, then halts. Second cold boot verifies canonical paths, genuine secd and language selection. AVX enabled.';d['migration_script_sha256']=hashlib.sha256(script).hexdigest();p.write_text(json.dumps(d,indent=2)+'\n')
print('Staged two-boot NVRAM and native HFS layout test')
