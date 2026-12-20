from pathlib import Path
import ast, shutil
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
begin='def command(s,timeout=45):'
end="stream.write(b'\\x03'); drain_prompt(0,240)"
helper='''setup_sequence=0
def command(s,timeout=45):
 global setup_sequence
 setup_sequence+=1
 marker='RAVYN_SETUP_ACK_'+str(setup_sequence)
 cmd=s+"; _rv_status=$?; printf '\\n"+marker+"=%d\\n' \\\"$_rv_status\\\""
 stream.write(cmd.encode('ascii')+b'\\r')
 print('serial_upload_chunk' if s.startswith("printf '%s'") else 'serial_command='+s[:100],flush=True)
 end=time.monotonic()+timeout
 pattern=re.compile(rb'(?:^|\\n)'+marker.encode()+rb'=([0-9]+)\\n')
 while time.monotonic()<end:
  read_once()
  match=pattern.search(bytes(captured[-65536:]).replace(b'\\r',b''))
  if match:
   status=int(match.group(1))
   if status: print('serial_command_exit='+str(status),flush=True)
   return status
  time.sleep(.02)
 raise TimeoutError('setup acknowledgement missing: '+marker+' command='+s[:100])
stream.write(b'\\x03\\r')
command('echo RAVYN_SETUP_CONNECTED',240)'''
def repair(t):
 a=t.index(begin); b=t.index(end,a)+len(end)
 return t[:a]+helper+t[b:]
name='install-monterey-iosurface302-cache-audit-20261023-t.py'
p=w/'tools'/name
t=p.read_text();u=repair(t);ast.parse(u)
backup=r/'build/serial-setup-before-acks-20261023';backup.mkdir(exist_ok=False)
shutil.copy2(p,backup/name)
p.write_text(u);shutil.copy2(p,r/'tools'/name)
# Extend the generator at a stable point, leaving the historical K template intact.
factory=r/'tools/create-monterey-iosurface302-session-20261023-l.py'
t=factory.read_text()
marker="extra=''\n"
assert t.count(marker)==1
addition='setup_begin='+repr(begin)+'\nsetup_end='+repr(end)+'\nsetup_helper='+repr(helper)+'\na=install.index(setup_begin);b=install.index(setup_end,a)+len(setup_end)\ninstall=install[:a]+setup_helper+install[b:]\n'
u=t.replace(marker,addition+marker)
ast.parse(u);shutil.copy2(factory,backup/factory.name);factory.write_text(u);shutil.copy2(factory,w/'tools'/factory.name)
shutil.copy2(w/'tools/repair-serial-setup-acks-20261023.py',r/'tools/repair-serial-setup-acks-20261023.py')
print('Replaced prompt-tail guesses with numbered shell exit acknowledgements in T and future generated installers.')
