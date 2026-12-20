import json
from pathlib import Path
from vncdotool import api
r=Path(r'C:\Users\Whoever\Documents\ravynOS');d=json.loads((r/'build/lab-account.json').read_text())
c=api.connect('127.0.0.1::5928',timeout=10)
try:
 c.mouseMove(505,384);c.pause(.5);c.mouseDown(1);c.pause(.2);c.mouseUp(1)
 for char in d['password']:c.keyPress(char)
 c.keyPress('enter');c.pause(8);c.captureScreen(str(r/'logs/smp-audit-8cpu-desktop.png'))
finally:c.disconnect();api.shutdown()
print('Submitted stored lab credentials through normal login window.')