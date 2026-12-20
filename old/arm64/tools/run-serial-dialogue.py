#!/usr/bin/env python3
"""Bounded serial dialogue through actual PL011 RX/TX; owns one QEMU child."""
from pathlib import Path
import argparse,json,socket,subprocess,time,select,hashlib,re
r=Path(__file__).resolve().parents[2];a=r/'arm64';p=argparse.ArgumentParser();p.add_argument('--name',required=True);p.add_argument('--profile',required=True);p.add_argument('--seconds',type=float,default=35);args=p.parse_args();assert re.fullmatch('[a-zA-Z0-9_-]+',args.name)
out=Path(args.profile);m=json.loads((out/'inputs.json').read_text());assert m['machine']=='ravyn-pi5-core';logs=a/'logs';prefix=logs/args.name;report=prefix.with_suffix('.json');assert not report.exists();qmp=logs/(args.name+'.qmp.sock');uart=logs/(args.name+'.uart.sock');assert not qmp.exists() and not uart.exists()
cmd=[str(a/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m.get('cpu_override','cortex-a76'),'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-qmp','unix:'+str(qmp)+',server=on,wait=off','-chardev','socket,id=console,path='+str(uart)+',server=on,wait=off','-serial','chardev:console','-no-reboot']
for name,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:cmd+=['-device','loader,file='+str(out/name)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE);started=time.monotonic();us=None;qs=None;transcript=bytearray();sent=[];events=[];stage=0;success=False;registers='';error=None
try:
 def connect(path):
  sock=socket.socket(socket.AF_UNIX);sock.settimeout(.1)
  while time.monotonic()-started<8:
   try:sock.connect(str(path));sock.settimeout(3);return sock
   except (FileNotFoundError,ConnectionRefusedError):
    if child.poll() is not None:raise RuntimeError('QEMU exited before socket readiness')
    time.sleep(.01)
  raise TimeoutError(str(path))
 us=connect(uart);qs=connect(qmp);qf=qs.makefile('rwb',buffering=0);json.loads(qf.readline())
 def qexecute(command,arguments=None):
  request={'execute':command}
  if arguments:request['arguments']=arguments
  qf.write(json.dumps(request).encode()+b'\n')
  while True:
   row=json.loads(qf.readline())
   if 'event' in row:events.append(row);continue
   if 'error' in row:raise RuntimeError(row)
   return row['return']
 qexecute('qmp_capabilities');us.setblocking(False)
 def send(command):
  us.sendall(command.encode());sent.append({'elapsed':time.monotonic()-started,'text':command});print('Sent stage',len(sent),flush=True)
 with (logs/(args.name+'-serial.raw')).open('xb') as capture:
  while time.monotonic()-started<args.seconds:
   if select.select([us],[],[],.05)[0]:
    chunk=us.recv(65536)
    if not chunk:break
    transcript.extend(chunk);capture.write(chunk);capture.flush()
   text=transcript.decode(errors='replace').replace('\r','')
   if stage==0 and 'RAVYN-PROMPT> ' in text:
    send('printf "INTERACTIVE-ONE=%s\\n" "$((9*7))"\n');stage=1
   elif stage==1 and re.search(r'^INTERACTIVE-ONE=63$',text,re.M) and text.count('RAVYN-PROMPT> ')>=2:
    send('/bin/echo RAVYN-EXTERNAL-OK; /bin/ls /bin\n');stage=2
   elif stage==2 and re.search(r'^RAVYN-EXTERNAL-OK$',text,re.M) and text.count('RAVYN-PROMPT> ')>=3:
    send('printf "INTERACTIVE-COMPLETE\\n"; exit 0\n');stage=3
   elif stage==3 and re.search(r'^INTERACTIVE-COMPLETE$',text,re.M) and 'child wait status=0x0000' in text and 'RAVYN ARM USERSPACE: tick' in text[text.index('child wait status=0x0000'):] :
    success=True;break
   if 'panic(' in text:break
 qexecute('stop');registers=qexecute('human-monitor-command',{'command-line':'info registers'});qexecute('quit')
except Exception as exc:error=repr(exc)
finally:
 for sock in [us,qs]:
  if sock:sock.close()
 if child.poll() is None:
  child.terminate()
  try:child.wait(timeout=3)
  except subprocess.TimeoutExpired:child.kill()
 stdout,stderr=child.communicate(timeout=5);(logs/(args.name+'-host.txt')).write_bytes(stdout+stderr)
result={'status':'PASS interactive serial dialogue' if success else 'FAIL/INCOMPLETE interactive serial dialogue','profile':str(out),'inputs':m,'command':cmd,'pid':child.pid,'qemu_exit':child.returncode,'elapsed_seconds':time.monotonic()-started,'sent':sent,'last_stage':stage,'error':error,'events':events,'uart':transcript.decode(errors='replace'),'registers':registers};report.write_text(json.dumps(result,indent=2));print(result['status']);print(result['uart'][-5000:]);raise SystemExit(0 if success else 1)