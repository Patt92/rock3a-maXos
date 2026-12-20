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
/bin/echo RAVYN_DSCL_USER501_TEST_BEGIN
/bin/echo --account-before--
/usr/bin/id 501
_run_bounded() {
  _label="$1"
  shift
  _output="/private/tmp/ravyn-dscl-${_label}.log"
  "$@" > "$_output" 2>&1 &
  _pid=$!
  _ticks=0
  while /bin/kill -0 "$_pid" 2>/dev/null && [ "$_ticks" -lt 15 ]; do /bin/sleep 1; _ticks=$((_ticks + 1)); done
  if /bin/kill -0 "$_pid" 2>/dev/null; then /bin/kill -TERM "$_pid"; /bin/echo "${_label}_TIMEOUT=1"; fi
  wait "$_pid"
  _status=$?
  /bin/echo "${_label}_EXIT=${_status}"
  /bin/cat "$_output"
}
if /usr/bin/id 501 >/dev/null 2>&1; then
  /bin/echo UID501_ALREADY_EXISTS=1
else
  _generated_uid=$(/usr/bin/uuidgen)
  _password=$(/usr/bin/uuidgen)
  _run_bounded create_record /usr/bin/dscl . -create /Users/ravynlab
  _run_bounded create_realname /usr/bin/dscl . -create /Users/ravynlab RealName "Ravyn Lab"
  _run_bounded create_uid /usr/bin/dscl . -create /Users/ravynlab UniqueID 501
  _run_bounded create_gid /usr/bin/dscl . -create /Users/ravynlab PrimaryGroupID 20
  _run_bounded create_shell /usr/bin/dscl . -create /Users/ravynlab UserShell /bin/zsh
  _run_bounded create_homepath /usr/bin/dscl . -create /Users/ravynlab NFSHomeDirectory /Users/ravynlab
  _run_bounded create_guid /usr/bin/dscl . -create /Users/ravynlab GeneratedUID "$_generated_uid"
  _run_bounded set_password /usr/bin/dscl . -passwd /Users/ravynlab "$_password"
  _run_bounded add_admin /usr/bin/dscl . -append /Groups/admin GroupMembership ravynlab
  unset _password _generated_uid
fi
/bin/echo --account-after--
/usr/bin/id 501
/usr/bin/id -un 501
/usr/bin/dscl . -read /Users/ravynlab
/usr/bin/plutil -lint /var/db/dslocal/nodes/Default/users/ravynlab.plist
/bin/ls -l /var/db/dslocal/nodes/Default/users/ravynlab.plist
/usr/sbin/createhomedir -c -u ravynlab > /private/tmp/ravyn-dscl-createhome.log 2>&1
/bin/echo CREATEHOMEDIR_EXIT=$?
/bin/cat /private/tmp/ravyn-dscl-createhome.log
/bin/ls -ld /Users/ravynlab
/bin/echo --loginwindow-kickstart--
/bin/launchctl kickstart -k system/com.apple.loginwindow
/bin/echo KICKSTART_EXIT=$?
/bin/sleep 30
/bin/echo --processes--
/bin/ps -axo uid,pid,ppid,state,comm | /usr/bin/grep -E 'WindowServer|loginwindow|logind|distnoted|Finder|Dock' || true
/bin/echo --launchd-loginwindow--
/bin/launchctl print system/com.apple.loginwindow
/bin/echo --display-registry--
/usr/sbin/ioreg -r -c IOFramebufferUserClient -l
/usr/sbin/ioreg -r -c IODisplayConnect -l
/usr/sbin/ioreg -r -c AppleDisplay -l
/bin/echo --focused-logs--
/usr/bin/log show --last 4m --style compact --predicate 'process == "loginwindow" OR process == "WindowServer" OR process == "opendirectoryd" OR process == "dscl"' 2>&1 | /usr/bin/tail -120
/bin/echo RAVYN_DSCL_USER501_TEST_END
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
 if any(x in line for x in ('RAVYN_DSCL_USER501_TEST','DSCL_','CREATEHOMEDIR','KICKSTART_EXIT','state =','runs =','pid =','getpwuid','IOFramebufferUserClient','IODisplayConnect','AppleDisplay','loginwindow-kickstart-test.sh')): print(line[:500])
