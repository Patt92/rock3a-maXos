from pathlib import Path
import ast,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=w/'tools/install-monterey-userfault-trace-20261023-v.py';t=p.read_text()
old="stream.write(b'\\x03\\r')\ncommand('set +H; echo RAVYN_SETUP_CONNECTED',240)"
assert t.count(old)==1
new="""# Named pipes exist before EFI reaches the single-user shell. Wait for that
# shell, including a prompt followed by asynchronous kernel logging.
boot_deadline=time.monotonic()+240
if a.log.exists() and b' root# ' in a.log.read_bytes():
 stream.write(b'\\x03\\r')
else:
 while b' root# ' not in bytes(captured[-65536:]).replace(b'\\r',b''):
  if time.monotonic()>boot_deadline: raise TimeoutError('single-user shell did not appear')
  read_once(); time.sleep(.02)
stream.write(b'\\x03\\r')
command('set +H; echo RAVYN_SETUP_CONNECTED',240)"""
t=t.replace(old,new);ast.parse(t);p.write_text(t);shutil.copy2(p,r/'tools'/p.name)
a=t.index('setup_sequence=0');b=t.index("command('mount -uw /')",a);helper=t[a:b].rstrip()
factory=r/'tools/create-monterey-iosurface302-session-20261023-l.py';f=factory.read_text();lines=f.splitlines(True)
ix=[i for i,l in enumerate(lines) if l.startswith('setup_helper=')];assert len(ix)==1
lines[ix[0]]='setup_helper='+repr(helper)+'\n';f=''.join(lines);ast.parse(f);factory.write_text(f);shutil.copy2(factory,w/'tools'/factory.name)
shutil.copy2(w/'tools/repair-serial-setup-bootwait-20261023.py',r/'tools/repair-serial-setup-bootwait-20261023.py')
print('Setup now waits for the actual single-user shell before sending commands.')
