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
/bin/sleep 50
exec >/dev/console 2>&1
/bin/echo RAVYN_STACKSHOT_SESSION_BEGIN
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
_probe() {
  _label="$1"; _pid="$2"
  /bin/echo "STACKSHOT_REQUEST label=${_label} pid=${_pid}"
  /System/Volumes/Data/cores/stackshot-read "$_pid" "/System/Volumes/Data/cores/stackshot-${_label}-j.kcdata" > "/private/tmp/stackshot-${_label}-j.log" 2>&1 &
  _child=$!; _ticks=0
  while /bin/kill -0 "$_child" 2>/dev/null && [ "$_ticks" -lt 30 ]; do /bin/sleep 1; _ticks=$((_ticks+1)); done
  if /bin/kill -0 "$_child" 2>/dev/null; then /bin/kill -KILL "$_child"; /bin/echo "STACKSHOT_TIMEOUT label=${_label}"; fi
  wait "$_child"; /bin/echo "STACKSHOT_EXIT label=${_label} code=$?"
  /bin/cat "/private/tmp/stackshot-${_label}-j.log"
}
_probe observer "$$"
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || _probe WindowServer "$ws"
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo LOGINWINDOW_KICKSTART_EXIT=$?
/bin/sleep 15
lw=$(/bin/launchctl print system/com.apple.loginwindow | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$lw" ] || _probe loginwindow "$lw"
/bin/echo --jobs--
/bin/launchctl print system/com.apple.WindowServer
/bin/launchctl print system/com.apple.loginwindow
/bin/echo --history--
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
/bin/echo --console-users--
/usr/sbin/ioreg -r -d 1 -c IOResources -l
/bin/echo RAVYN_STACKSHOT_SESSION_END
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
command('mount -uw /'); command('ls -ld /tmp /private/tmp /System/Volumes/Data/private/tmp'); command('od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo'); command('if test -f /tmp/.CoreDisplayIOFBOpenInfo; then mv /tmp/.CoreDisplayIOFBOpenInfo /System/Volumes/Data/cores/CoreDisplayIOFBOpenInfo.before-stackshot-j; fi'); command('test ! -e /tmp/.CoreDisplayIOFBOpenInfo'); command('stty -echo'); command('mkdir -p /System/Volumes/Data/cores /System/Volumes/Data/Library/LaunchDaemons')
obs_b64=base64.b64encode(observer.encode()).decode(); plist_b64=base64.b64encode(plist.encode()).decode()
commands=[': > /tmp/ravyn-loginwindow-observer.b64']
for i in range(0,len(obs_b64),350): commands.append("printf '%s' '"+obs_b64[i:i+350]+"' >> /tmp/ravyn-loginwindow-observer.b64")
commands += ['base64 -D /tmp/ravyn-loginwindow-observer.b64 > /System/Volumes/Data/cores/loginwindow-kickstart-test.sh','chmod 755 /System/Volumes/Data/cores/loginwindow-kickstart-test.sh',': > /tmp/ravyn-loginwindow-plist.b64']
for i in range(0,len(plist_b64),350): commands.append("printf '%s' '"+plist_b64[i:i+350]+"' >> /tmp/ravyn-loginwindow-plist.b64")
commands += ['base64 -D /tmp/ravyn-loginwindow-plist.b64 > /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.loginwindow-kickstart-test.plist','chmod 644 /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.loginwindow-kickstart-test.plist','plutil -lint /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.loginwindow-kickstart-test.plist','shasum -a 256 /System/Volumes/Data/cores/loginwindow-kickstart-test.sh','sync']
probe_path=Path(r'C:\Users\Whoever\Documents\ravynOS\build\stackshot-read-20261023')
probe_data=probe_path.read_bytes()
assert hashlib.sha256(probe_data).hexdigest()=='41d127dee8af3c55cc6187e94fb74cd7aa8fcf6e44e062d154a529c36900eff8'
probe_b64=base64.b64encode(probe_data).decode()
commands.append(': > /tmp/ravyn-stackshot.b64')
for i in range(0,len(probe_b64),350): commands.append("printf '%s' '"+probe_b64[i:i+350]+"' >> /tmp/ravyn-stackshot.b64")
commands.extend(['base64 -D /tmp/ravyn-stackshot.b64 > /System/Volumes/Data/cores/stackshot-read','chmod 755 /System/Volumes/Data/cores/stackshot-read','shasum -a 256 /System/Volumes/Data/cores/stackshot-read','sync'])
for c in commands: command(c,60)
stream.write(b'exit\r')
end=time.monotonic()+a.capture_seconds
while time.monotonic()<end:
 read_once(a.log); time.sleep(.02)
stream.close(); a.log.write_bytes(captured)
text=captured.decode('utf-8','replace').replace('\x00','')
print(f'commands={len(commands)} observer_sha256={hashlib.sha256(observer.encode()).hexdigest()} plist_sha256={hashlib.sha256(plist.encode()).hexdigest()} serial_bytes={len(captured)} log={a.log}')
for line in text.replace('\r','\n').splitlines():
 if any(x in line for x in ('RAVYN_STACKSHOT_SESSION','STACKSHOT','USERSTACK','THREAD tid','SHAREDCACHE','LOGINWINDOW_KICKSTART_EXIT','RAVYN-ABRT-STACK','RAVYN-EXIT','state =','runs =','pid =','getpwuid','IOFramebufferUserClient','IODisplayConnect','AppleDisplay','loginwindow-kickstart-test.sh')): print(line[:500])
