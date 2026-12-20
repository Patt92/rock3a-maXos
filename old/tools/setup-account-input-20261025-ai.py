"""Enter the local lab account into the observed AI guest setup fields."""
import argparse
import json
from pathlib import Path
import secrets
import string
from vncdotool import api

p = argparse.ArgumentParser()
p.add_argument('--phase', required=True, choices=['identity', 'passwords', 'login'])
p.add_argument('--screen', type=Path, required=True)
a = p.parse_args()
root = Path(r'C:\Users\Whoever\Documents\ravynOS')
credential = root / 'build/private/monterey-lab-account-20261025-ai.json'
credential.parent.mkdir(parents=True, exist_ok=True)
if not credential.exists():
    credential.write_text(json.dumps({
        'full_name': 'ravyn lab',
        'account_name': 'ravynlab',
        'password': ''.join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(20)),
        'purpose': 'Disposable local Monterey development VM account; no cloud account.',
    }, indent=2) + '\n')
account = json.loads(credential.read_text())
c = api.connect('127.0.0.1::6028', timeout=10)

def click(x, y):
    c.mouseMove(x, y)
    c.pause(.25)
    c.mouseDown(1)
    c.pause(.15)
    c.mouseUp(1)
    c.pause(.25)

def enter(value):
    for ch in value:
        c.keyPress('space' if ch == ' ' else ch)
        c.pause(.12)

try:
    if a.phase == 'identity':
        click(440, 291)
        enter(account['full_name'])
        click(444, 375)
    elif a.phase == 'passwords':
        click(444, 375)
        enter(account['password'])
        click(598, 375)
        enter(account['password'])
    else:
        click(512, 474)
        enter(account['password'])
        c.keyPress('enter')
        c.pause(5)
    c.pause(2)
    c.captureScreen(str(a.screen))
finally:
    c.disconnect()
    api.shutdown()
print('Entered ' + a.phase + '; credential retained locally without printing it.')
