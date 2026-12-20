from pathlib import Path
import ast,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');name='monterey-protected-exception-20261025-ah'
s=(w/'tools/install-monterey-spawn-failure-trace-20261025-ag.py').read_text();ast.parse(s);assert 'HFS repair did not converge' in s and 'LOGIND_STALE_BOOT_MARKER_REMOVED' in s
p=Path('tools/install-'+name+'.py');(w/p).write_text(s);shutil.copy2(w/p,r/p)
q=[{'id':'power_ah','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-ah.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},{'id':'session_state_ah','command':'/bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "Setup Assistant|loginwindow|WindowServer|logind|Dock|SystemUIServer"'}]
(w/('build/'+name+'-commands.json')).write_text(json.dumps(q,indent=2)+'\n')
p=Path('logs/'+name+'-vm.json');v=json.loads((w/p).read_text());v['experiment']='Cleanly halted AG COW parent. Real protected-identity exception behavior4/RPC2408 with live task identity token delivery and64-bit validation. Native setup session/GUI agent spawn test, AVX enabled, original DiskImages, genuine EFI commit and preboot stale marker cleanup. Corpse-token lifetime remains explicitly unsupported in this initial backend. No PID1 debugger.'
for base in (r,w):(base/p).write_text(json.dumps(v,indent=2)+'\n')
print('AH validated installer staged; ready to boot')
