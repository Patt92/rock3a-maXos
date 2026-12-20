#!/usr/bin/env python3
"""Send shell commands to this lab's guest console and capture evidence."""
import argparse
import time
from pathlib import Path
from vncdotool import api

parser = argparse.ArgumentParser()
parser.add_argument("--server", default="127.0.0.1::5925")
parser.add_argument("--pause", type=float, default=2)
parser.add_argument("--capture", required=True)
parser.add_argument("commands", nargs="+")
args = parser.parse_args()
client = api.connect(args.server)
try:
    for command in args.commands:
        print(command, flush=True)
        # ravynOS's PS/2 path needs explicit Shift for punctuation keysyms.
        for character in command:
            if character in '~!@#$%^&*()_+{}|:"<>?':
                client.keyPress("shift-" + character)
            else:
                client.keyPress(character)
            time.sleep(0.04)
        client.keyPress("enter")
        time.sleep(args.pause)
    client.captureScreen(args.capture)
finally:
    client.disconnect()
    api.shutdown()
