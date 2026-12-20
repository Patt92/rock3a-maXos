"""Queue actual OpenDirectory password checks without printing credentials."""
from pathlib import Path
import argparse
import json
import re
import shlex

p = argparse.ArgumentParser()
p.add_argument('--set-password', action='store_true')
p.add_argument('--label', help='Unique native check prefix')
a = p.parse_args()
r = Path(r'C:\Users\Whoever\Documents\ravynOS')
c = json.loads((r / 'build/private/monterey-lab-account-20261025-ai.json').read_text())
p = r / 'build/monterey-protected-meta-20261025-ai-resume-commands.json'
q = json.loads(p.read_text())
prefix = a.label or ('account_reset_' if a.set_password else 'account_')
assert re.fullmatch('[a-zA-Z0-9_]{1,40}', prefix)
assert not any(x['id'] == prefix + 'real_password_check' for x in q)
if a.set_password:
    q.append({'id': prefix + 'set_password', 'command':
        'stty -echo; /usr/bin/dscl . -passwd /Users/' + c['account_name'] + ' ' + shlex.quote(c['password']) + '; rc=$?; echo NATIVE_PASSWORD_SET_EXIT=$rc; exit "$rc"'})
q.append({'id': prefix + 'real_password_check', 'command':
    'stty -echo; /usr/bin/dscl . -authonly ' + shlex.quote(c['account_name']) + ' ' + shlex.quote(c['password']) + '; rc=$?; echo REAL_PASSWORD_AUTH_EXIT=$rc; exit "$rc"'})
q.append({'id': prefix + 'wrong_password_check', 'command':
    '/usr/bin/dscl . -authonly ' + shlex.quote(c['account_name']) + ' ' + shlex.quote(c['password'] + 'invalid') + '; rc=$?; echo WRONG_PASSWORD_AUTH_EXIT=$rc; test "$rc" -ne 0'})
temp = p.with_suffix('.tmp')
temp.write_text(json.dumps(q, indent=2) + '\n')
temp.replace(p)
print('Queued genuine OpenDirectory positive/negative checks. This local queue contains generated lab credentials; exclude it from deliverables.')
