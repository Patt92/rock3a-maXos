"""Perform explicit lab-guest VNC input and retain the resulting screenshot."""
import argparse
import json
from pathlib import Path
from vncdotool import api

p = argparse.ArgumentParser()
p.add_argument('--actions', required=True, help='JSON array: [method, arguments...]')
p.add_argument('--screen', required=True, type=Path)
p.add_argument('--server', default='127.0.0.1::5926')
a = p.parse_args()
actions = json.loads(a.actions)
allowed = {'keyPress', 'mouseMove', 'mousePress', 'mouseDown', 'mouseUp', 'pause'}
if not isinstance(actions, list) or any(not isinstance(x, list) or not x or x[0] not in allowed for x in actions):
    p.error('Unsupported action list')
c = api.connect(a.server, timeout=10)
try:
    for method, *args in actions:
        getattr(c, method)(*args)
    c.captureScreen(str(a.screen))
    a.screen.with_suffix('.actions.json').write_text(json.dumps(actions, indent=2))
finally:
    c.disconnect()
    api.shutdown()
