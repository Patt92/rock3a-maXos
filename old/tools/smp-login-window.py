"""Submit the stored lab account through the observed diagnostic login window."""
import argparse,json
from pathlib import Path
from vncdotool import api
p=argparse.ArgumentParser();p.add_argument('--screen',type=Path,required=True);a=p.parse_args()
root=Path(r'C:\Users\Whoever\Documents\ravynOS')
account=json.loads((root/'build/lab-account.json').read_text())
client=api.connect('127.0.0.1::5928',timeout=10)
try:
    client.mouseMove(505,384);client.mouseDown(1);client.pause(.15);client.mouseUp(1);client.pause(.3)
    client.keyPress('super-a');client.pause(.2)
    client.keyPress('bsp');client.pause(.3)
    for char in account['password']:
        client.keyPress(char);client.pause(.12)
    client.keyPress('enter');client.pause(8);client.captureScreen(str(a.screen))
finally:
    client.disconnect();api.shutdown()
print('Submitted stored lab credentials through loginwindow; inspect the captured result.')
