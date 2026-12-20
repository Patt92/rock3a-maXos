from pathlib import Path
import ast,re,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=w/'tools/install-monterey-iosurface302-cache-audit-20261023-t.py'
t=p.read_text();a=t.index('setup_sequence=0');b=t.index("command('mount -uw /')",a)
helper=t[a:b].rstrip()
assert 'printf \'\\\\n' in helper and 'set +H' in helper
factory=r/'tools/create-monterey-iosurface302-session-20261023-l.py'
text=factory.read_text();lines=text.splitlines(True)
indices=[i for i,l in enumerate(lines) if l.startswith('setup_helper=')]
assert len(indices)==1
lines[indices[0]]='setup_helper='+repr(helper)+'\n'
out=''.join(lines);ast.parse(out);factory.write_text(out)
for source,dest in [(p,r/'tools'/p.name),(factory,w/'tools'/factory.name),(w/'tools/fix-serial-ack-escaping-20261023.py',r/'tools/fix-serial-ack-escaping-20261023.py')]:shutil.copy2(source,dest)
print('Corrected literal shell newline escapes, disabled interactive history, and separated background-PID expansion from the status suffix.')
