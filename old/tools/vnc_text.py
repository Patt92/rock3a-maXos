"""Type visible ASCII text into the observed lab guest and retain the screen."""
import argparse
import json
from pathlib import Path
from vncdotool import api

p = argparse.ArgumentParser()
p.add_argument('--server', required=True)
p.add_argument('--text', required=True)
p.add_argument('--enter', action='store_true')
p.add_argument('--screen', type=Path, required=True)
p.add_argument('--delay', type=float, default=.06)
a = p.parse_args()
if not .02 <= a.delay <= 1 or any(ch not in '\n\t' and not 32 <= ord(ch) <= 126 for ch in a.text):
    p.error('Expected visible ASCII, newline or tab; delay .02..1 seconds')
c = api.connect(a.server, timeout=10)
shifted = dict(zip('~!@#$%^&*()_+{}|:"<>?', '`1234567890-=[]\\;\',./'))
try:
    for ch in a.text:
        if ch in shifted:
            base = shifted[ch]
            key = 'shift-' + ('minus' if base == '-' else base)
        elif 'A' <= ch <= 'Z':
            key = 'shift-' + ch.lower()
        else:
            key = {'\n': 'enter', '\t': 'tab', ' ': 'space'}.get(ch, ch)
        c.keyPress(key)
        c.pause(a.delay)
    if a.enter:
        c.keyPress('enter')
    c.pause(3)
    c.captureScreen(str(a.screen))
    a.screen.with_suffix('.typed.json').write_text(json.dumps({'server': a.server, 'text': a.text, 'enter': a.enter, 'delay': a.delay}, indent=2) + '\n')
finally:
    c.disconnect()
    api.shutdown()
