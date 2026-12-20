#!/usr/bin/env python3
"""Send one paced UART line or capture the actual QEMU scanout through QMP."""
from pathlib import Path
import argparse,json,socket,time,hashlib
from PIL import Image
r=Path(__file__).resolve().parents[2];logs=r/"arm64/logs"
p=argparse.ArgumentParser();p.add_argument("--name",required=True);g=p.add_mutually_exclusive_group(required=True);g.add_argument("--send-file",type=Path);g.add_argument("--screenshot",type=Path);g.add_argument("--quit",action="store_true");p.add_argument("--expect");p.add_argument("--reply-timeout",type=float);a=p.parse_args()
if a.reply_timeout is not None and a.reply_timeout <= 0:p.error("--reply-timeout must be positive")
record={"time":time.time(),"action":None}
if a.send_file:
    data=a.send_file.read_bytes()
    assert data.endswith(b"\n") and b"\n" not in data[:-1] and b"\r" not in data and len(data)<=320
    s=socket.socket(socket.AF_UNIX);s.settimeout(3);s.connect(str(logs/(a.name+".uart.sock")))
    for at in range(0,len(data),48):s.sendall(data[at:at+48]);time.sleep(.01)
    # Keep the backend connected until QEMU drains UART input and returns output.
    s.settimeout(.1);reply=bytearray();deadline=time.monotonic()+(a.reply_timeout if a.reply_timeout is not None else (12 if a.expect else 1))
    while time.monotonic()<deadline:
        try:
            chunk=s.recv(65536)
            if not chunk:break
            reply.extend(chunk)
        except socket.timeout:pass
        if a.expect and ("\n"+a.expect+"\n") in reply.decode(errors="replace").replace("\r",""):break
    s.close();record.update(action="UART input",command=data.decode(),bytes=len(data),reply=reply.decode(errors="replace"))
    if a.expect:record["expected_output_seen"]=("\n"+a.expect+"\n") in reply.decode(errors="replace").replace("\r","")
else:
    s=socket.socket(socket.AF_UNIX);s.settimeout(10);s.connect(str(logs/(a.name+".qmp.sock")));f=s.makefile("rwb",buffering=0);f.readline()
    def execute(command,args=None):
        req={"execute":command}
        if args:req["arguments"]=args
        f.write(json.dumps(req).encode()+b"\n")
        while True:
            response=json.loads(f.readline())
            if "error" in response:raise RuntimeError(response)
            if "return" in response:return response["return"]
    execute("qmp_capabilities")
    if a.quit:
        execute("quit");record.update(action="QMP quit")
    else:
        image=a.screenshot.resolve();assert image.is_relative_to(logs) and not image.exists()
        ppm=image.with_suffix(".ppm");assert not ppm.exists()
        execute("screendump",{"filename":str(ppm)})
        im=Image.open(ppm);im.save(image)
        record.update(action="QMP scanout screenshot",path=str(image),size=im.size,extrema=im.getextrema(),
                      sha256=hashlib.sha256(image.read_bytes()).hexdigest())
    s.close()
with (logs/(a.name+"-control.jsonl")).open("a") as f:f.write(json.dumps(record)+"\n")
print(json.dumps(record))
