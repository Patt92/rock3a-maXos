from pathlib import Path
import ast,base64,gzip,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');name='monterey-protected-meta-20261025-ai'
s=(w/'tools/install-monterey-spawn-failure-trace-20261025-ag.py').read_text()
binary=(r/'build/exception-protected-native-probe-20261025').read_bytes();blob=base64.b64encode(gzip.compress(binary,mtime=0)).decode();path='/cores/exception-protected-native-probe'
extra=[': > /tmp/exception-protected-ai.b64']
for i in range(0,len(blob),80):extra.append("printf '%s' '"+blob[i:i+80]+"' >> /tmp/exception-protected-ai.b64")
extra+=['base64 -D /tmp/exception-protected-ai.b64 | /usr/bin/gzip -dc > '+path,'chmod 755 '+path,'shasum -a 256 '+path,path,'/bin/sync']
needle='for c in commands:\n';assert s.count(needle)==1;s=s.replace(needle,'commands.extend('+repr(extra)+')\n'+needle);ast.parse(s)
p=Path('tools/install-'+name+'.py');(w/p).write_text(s);shutil.copy2(w/p,r/p)
q=[{'id':'power_ai','command':'/usr/bin/caffeinate -dims > /cores/caffeinate-ai.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},{'id':'session_state_ai','command':'/bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "Setup Assistant|loginwindow|WindowServer|logind|Dock|SystemUIServer"'}]
(w/('build/'+name+'-commands.json')).write_text(json.dumps(q,indent=2)+'\n')
p=Path('logs/'+name+'-vm.json');v=json.loads((w/p).read_text());v['experiment']='Clean AG parent. Full protected live exception behavior/RPC plus deterministic metaclass representation accessor. Before multiuser, native probe exercises this process/child only: install validation, genuine RPC2408 token/threadID, actual fault address, NAME capability/PID, normal SIGSEGV fallback, stale identity rejection. Any nonzero preflight aborts. Original DiskImages/NVRAM/HFS preparation preserved. No PID1 debugger; AVX enabled; corpse-token support remains open.';v['native_probe_sha256']=hashlib.sha256(binary).hexdigest()
for base in (r,w):(base/p).write_text(json.dumps(v,indent=2)+'\n')
print('AI validated installer and native child-only exception probe staged',len(extra),'commands')
