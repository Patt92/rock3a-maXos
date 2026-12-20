#!/usr/bin/env python3
# Install loginwindow and process-sampling observer through a single-user VM serial shell.
import argparse, base64, ctypes, hashlib, msvcrt, re, time
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--pipe-name',required=True,help='Windows named-pipe name without the \\\\.\\pipe\\ prefix')
p.add_argument('--log',required=True,type=Path)
p.add_argument('--capture-seconds',type=int,default=260)
a=p.parse_args()
pipe=r'\\.\pipe'+'\\'+a.pipe_name
a.log.parent.mkdir(parents=True,exist_ok=True)
observer=r'''#!/bin/sh
/bin/sleep 90
exec >/dev/console 2>&1
/bin/echo RAVYN_LOGINWINDOW_SAMPLE_BEGIN
/bin/echo --kickstart--
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo KICKSTART_EXIT=$?
/bin/sleep 15
/bin/echo --launchd-loginwindow--
/bin/launchctl print system/com.apple.loginwindow
/bin/echo --processes--
/bin/ps -axo uid,pid,ppid,state,comm | /usr/bin/grep -E 'WindowServer|loginwindow|logind|opendirectoryd' || true
/bin/echo --windowserver-sample--
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
/bin/echo WindowServer_PID=$ws
[ -n "$ws" ] && /usr/bin/sample "$ws" 4 2>&1 | /usr/bin/head -100 || /bin/echo no-WindowServer-PID
/bin/echo --loginwindow-sample--
lw=$(/bin/launchctl print system/com.apple.loginwindow | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
/bin/echo loginwindow_PID=$lw
[ -n "$lw" ] && /usr/bin/sample "$lw" 4 2>&1 | /usr/bin/head -100 || /bin/echo no-loginwindow-PID
/bin/echo --directory-service--
/bin/launchctl print system/com.apple.opendirectoryd
/usr/bin/dscl . -read /Users/root
/usr/bin/dscl /Search -read /Users/root
/usr/bin/id 501
/bin/ls -la /var/db/dslocal/nodes/Default/users
/bin/echo --opendirectoryd-stderr--
/usr/bin/tail -80 /private/tmp/opendirectoryd-dyld.stderr.log
/bin/echo --launchd-errors--
/usr/bin/tail -120 /private/var/log/com.apple.xpc.launchd/launchd.log | /usr/bin/grep -Ei 'loginwindow|WindowServer|opendirectoryd|getpwuid|501|error|failed|assert' | /usr/bin/tail -60
/bin/echo RAVYN_LOGINWINDOW_SAMPLE_END
'''
plist='''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.ravynos.lab.loginwindow-kickstart-test</string>
<key>ProgramArguments</key><array><string>/bin/sh</string><string>/System/Volumes/Data/cores/loginwindow-kickstart-test.sh</string></array>
<key>RunAtLoad</key><true/><key>UserName</key><string>root</string>
<key>StandardOutPath</key><string>/dev/console</string><key>StandardErrorPath</key><string>/dev/console</string>
</dict></plist>
'''
stream=None
for _ in range(600):
 try: stream=open(pipe,'r+b',buffering=0); break
 except OSError: time.sleep(.2)
if stream is None: raise TimeoutError('serial pipe did not appear')
handle=ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
peek=ctypes.windll.kernel32.PeekNamedPipe
peek.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong,ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong),ctypes.c_void_p]; peek.restype=ctypes.c_int
captured=bytearray(); prompt=re.compile(rb'(?:^|\r?\n)[^\r\n]{0,96}(?:#|%|\$) $')
def read_once(log=None):
 n=ctypes.c_ulong()
 if not peek(handle,None,0,None,ctypes.byref(n),None): raise ctypes.WinError()
 if n.value:
  block=stream.read(min(n.value,65536)); captured.extend(block)
  if log:
   with log.open('ab') as f:f.write(block);f.flush()
  return True
 return False
def drain_prompt(start,timeout):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  tail=bytes(captured[start:])[-4096:].rstrip(b'\r\n')
  m=prompt.search(tail)
  if m and m.end()==len(tail): return
  read_once(); time.sleep(.02)
 raise TimeoutError(f'root prompt not seen; captured {len(captured)} bytes')
def command(s,timeout=45):
 start=len(captured); stream.write(s.encode('ascii')+b'\r'); drain_prompt(start,timeout)
stream.write(b'\x03'); drain_prompt(0,240)
command('mount -uw /'); command('stty -echo'); command('mkdir -p /System/Volumes/Data/cores /System/Volumes/Data/Library/LaunchDaemons')
obs_b64=base64.b64encode(observer.encode()).decode(); plist_b64=base64.b64encode(plist.encode()).decode()
commands=[': > /tmp/ravyn-loginwindow-observer.b64']
for i in range(0,len(obs_b64),350): commands.append("printf '%s' '"+obs_b64[i:i+350]+"' >> /tmp/ravyn-loginwindow-observer.b64")
commands += ['base64 -D /tmp/ravyn-loginwindow-observer.b64 > /System/Volumes/Data/cores/loginwindow-kickstart-test.sh','chmod 755 /System/Volumes/Data/cores/loginwindow-kickstart-test.sh',': > /tmp/ravyn-loginwindow-plist.b64']
for i in range(0,len(plist_b64),350): commands.append("printf '%s' '"+plist_b64[i:i+350]+"' >> /tmp/ravyn-loginwindow-plist.b64")
commands += ['base64 -D /tmp/ravyn-loginwindow-plist.b64 > /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.loginwindow-kickstart-test.plist','chmod 644 /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.loginwindow-kickstart-test.plist','plutil -lint /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.loginwindow-kickstart-test.plist','shasum -a 256 /System/Volumes/Data/cores/loginwindow-kickstart-test.sh','sync']
for c in commands: command(c,60)
stream.write(b'exit\r')
end=time.monotonic()+a.capture_seconds
while time.monotonic()<end:
 read_once(a.log); time.sleep(.02)
stream.close(); a.log.write_bytes(captured)
text=captured.decode('utf-8','replace').replace('\x00','')
print(f'commands={len(commands)} observer_sha256={hashlib.sha256(observer.encode()).hexdigest()} plist_sha256={hashlib.sha256(plist.encode()).hexdigest()} serial_bytes={len(captured)} log={a.log}')
for line in text.replace('\r','\n').splitlines():
 if any(x in line for x in ('RAVYN_LOGINWINDOW_TEST','KICKSTART_EXIT','state =','runs =','pid =','getpwuid','IOFramebufferUserClient','IODisplayConnect','AppleDisplay','Syntax OK','loginwindow-kickstart-test.sh')): print(line[:500])
