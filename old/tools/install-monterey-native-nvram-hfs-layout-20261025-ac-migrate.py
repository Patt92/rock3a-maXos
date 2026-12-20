#!/usr/bin/env python3
# Install loginwindow and process-sampling observer through a single-user VM serial shell.
import argparse, base64, ctypes, hashlib, msvcrt, re, time, json, shlex
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--pipe-name',required=True,help='Windows named-pipe name without the \\\\.\\pipe\\ prefix')
p.add_argument('--log',required=True,type=Path)
p.add_argument('--capture-seconds',type=int,default=260)
p.add_argument('--queue',required=True,type=Path)
a=p.parse_args()
pipe=r'\\.\pipe'+'\\'+a.pipe_name
a.log.parent.mkdir(parents=True,exist_ok=True)
observer=r'''#!/bin/sh
/bin/sleep 50
exec >/dev/console 2>&1
/bin/echo RAVYN_IOSURFACE_SESSION_BEGIN
/usr/sbin/ioreg -r -c IOSurfaceRoot -l
/usr/sbin/ioreg -r -c IOSurfaceRootUserClient -l
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || /System/Volumes/Data/cores/stackshot-read "$ws" /System/Volumes/Data/cores/stackshot-WindowServer-l.kcdata
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo LOGINWINDOW_KICKSTART_EXIT=$?
/bin/sleep 30
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || /System/Volumes/Data/cores/stackshot-read "$ws" /System/Volumes/Data/cores/stackshot-WindowServer-late-l.kcdata
lw=$(/bin/launchctl print system/com.apple.loginwindow | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$lw" ] || /System/Volumes/Data/cores/stackshot-read "$lw" /System/Volumes/Data/cores/stackshot-loginwindow-l.kcdata
/bin/launchctl print system/com.apple.WindowServer
/bin/launchctl print system/com.apple.loginwindow
/bin/launchctl print system/com.ravynos.lab.serial-shell
/usr/sbin/ioreg -r -d 1 -c IOResources -l
/bin/echo RAVYN_IOSURFACE_SESSION_END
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
 if log is None: log=a.log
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
setup_sequence=0
def command(s,timeout=45):
 global setup_sequence
 setup_sequence+=1
 marker='RAVYN_SETUP_ACK_'+str(setup_sequence)
 cmd=s+" ; _rv_status=$?; printf '\\n"+marker+"=%d\\n' \"$_rv_status\""
 stream.write(cmd.encode('ascii')+b'\r')
 print('serial_upload_chunk' if s.startswith("printf '%s'") else 'serial_command='+s[:100],flush=True)
 end=time.monotonic()+timeout
 pattern=re.compile(rb'(?:^|\n)'+marker.encode()+rb'=([0-9]+)\n')
 while time.monotonic()<end:
  read_once()
  match=pattern.search(bytes(captured[-65536:]).replace(b'\r',b''))
  if match:
   status=int(match.group(1))
   if status: print('serial_command_exit='+str(status),flush=True)
   return status
  time.sleep(.02)
 raise TimeoutError('setup acknowledgement missing: '+marker+' command='+s[:100])
# Named pipes exist before EFI reaches the single-user shell. Wait for that
# shell, including a prompt followed by asynchronous kernel logging.
boot_deadline=time.monotonic()+240
if a.log.exists() and b' root# ' in a.log.read_bytes():
 stream.write(b'\x03\r')
else:
 while b' root# ' not in bytes(captured[-65536:]).replace(b'\r',b''):
  if time.monotonic()>boot_deadline: raise TimeoutError('single-user shell did not appear')
  read_once(); time.sleep(.02)
stream.write(b'\x03\r')
command('set +H; echo RAVYN_SETUP_CONNECTED',240)
command('/sbin/fsck -fy',180); command('mount -uw /'); command('ls -ld /tmp /private/tmp /System/Volumes/Data/private/tmp'); command('od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo'); command('if test -f /tmp/.CoreDisplayIOFBOpenInfo; then mv /tmp/.CoreDisplayIOFBOpenInfo /System/Volumes/Data/cores/CoreDisplayIOFBOpenInfo.before-iosurface302-l; fi'); command('test ! -e /tmp/.CoreDisplayIOFBOpenInfo'); command('stty -echo'); command('mkdir -p /System/Volumes/Data/cores /System/Volumes/Data/Library/LaunchDaemons')
commands=['/usr/sbin/ioreg -r -c AppleEFIRuntime -l', '/usr/sbin/ioreg -r -c AppleEFINVRAM -l', '/usr/sbin/nvram "prev-lang:kbd=en-US:0"; /bin/echo NVRAM_SET_EXIT=$?; /usr/sbin/nvram prev-lang:kbd; /bin/echo NVRAM_READ_EXIT=$?', ': > /tmp/ravyn-private-layout.b64', "printf '%s' 'IyEvYmluL3NoCiMgU2luZ2xlLXVzZXIgbWlncmF0aW9uIGZvciB0aGUgaXNvbGF0ZWQsIHNpbmdsZS1IRlMtdm9sdW1lIE1vbnRlcmV5IGxhYi4KIyBLZWVwIC9wcml2YXRlIGNhbm9uaWNhbCBhbmQgcHJlc2VydmUgRGF0YS9wcml2YXRlIGFzIGEgY29tcGF0aWJpbGl0eSBhbGlhcy4Kc2V0IC1ldQp0ZXN0ICIkKC91c3IvYmluL2lkIC11KSIgPSAwCnRlc3QgIiQoL3Vzci9iaW4vdW5hbWUgLXMpIiA9IERhcndpbgppZiB0ZXN0IC1kIC9wcml2YXRlICYmICEgdGVzdCAtTCAvcHJpdmF0ZSAmJiB0ZXN0IC1MIC9TeXN0ZW0vVm9s' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'dW1lcy9EYXRhL3ByaXZhdGU7IHRoZW4KICAgIHRlc3QgIiQoL3Vzci9iaW4vcmVhZGxpbmsgL1N5c3RlbS9Wb2x1bWVzL0RhdGEvcHJpdmF0ZSkiID0gLi4vLi4vLi4vcHJpdmF0ZQogICAgdGVzdCAiJCgvdXNyL2Jpbi9zdGF0IC1mICclZDolaScgL3ByaXZhdGUpIiA9ICIkKC91c3IvYmluL3N0YXQgLUxmICclZDolaScgL1N5c3RlbS9Wb2x1bWVzL0RhdGEvcHJpdmF0ZSkiCiAgICAvYmluL2VjaG8gUkFWWU5fUFJJVkFURV9MQVlPVVRfQUxSRUFEWV9DQU5PTklDQUwKICAgIGV4aXQgMApmaQp0ZXN0IC1MIC9wcml2YXRlCnRl' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'c3QgIiQoL3Vzci9iaW4vcmVhZGxpbmsgL3ByaXZhdGUpIiA9IFN5c3RlbS9Wb2x1bWVzL0RhdGEvcHJpdmF0ZQp0ZXN0IC1kIC9TeXN0ZW0vVm9sdW1lcy9EYXRhL3ByaXZhdGUKdGVzdCAhIC1MIC9TeXN0ZW0vVm9sdW1lcy9EYXRhL3ByaXZhdGUKdGVzdCAiJCgvdXNyL2Jpbi9zdGF0IC1mICclZCcgLykiID0gIiQoL3Vzci9iaW4vc3RhdCAtZiAnJWQnIC9TeXN0ZW0vVm9sdW1lcy9EYXRhL3ByaXZhdGUpIgojIFJlZnVzZSBhIGxpdmUgZ3JhcGhpY2FsL3NlcnZpY2VzIG1pZ3JhdGlvbi4KaWYgL2Jpbi9wcyAtYXhvIGNvbW0g' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'fCAvdXNyL2Jpbi9lZ3JlcCAnL1dpbmRvd1NlcnZlciR8L2xvZ2lud2luZG93JHwvc2VjZCQnID4vZGV2L251bGw7IHRoZW4KICAgIC9iaW4vZWNobyBSQVZZTl9QUklWQVRFX0xBWU9VVF9SRUZVU0VEX0xJVkVfU0VSVklDRVMKICAgIGV4aXQgMQpmaQppZGVudGl0eT0kKC91c3IvYmluL3N0YXQgLWYgJyVkOiVpOiVwOiV1OiVnJyAvU3lzdGVtL1ZvbHVtZXMvRGF0YS9wcml2YXRlKQpmbGFncz0kKC91c3IvYmluL3N0YXQgLWYgJyVTZicgL1N5c3RlbS9Wb2x1bWVzL0RhdGEvcHJpdmF0ZSkKL2Jpbi9lY2hvICJSQVZZTl9QUklW' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'QVRFX0xBWU9VVF9CRUZPUkUgaWRlbnRpdHk9JGlkZW50aXR5IGZsYWdzPSRmbGFncyIKL3Vzci9iaW4vc3RhdCAtZiAnJU4gJWQ6JWk6JXA6JXU6JWcgJVNmJyAvcHJpdmF0ZSAvU3lzdGVtL1ZvbHVtZXMvRGF0YS9wcml2YXRlCi9iaW4vY2hmbGFncyBub3N1bmxuayAvU3lzdGVtL1ZvbHVtZXMvRGF0YS9wcml2YXRlCiMgL3ByaXZhdGUgd2FzIHByb3ZlZCB0byBiZSBwcmVjaXNlbHkgdGhlIHN0YWdpbmcgc3ltbGluayBhYm92ZS4KL2Jpbi9ybSAvcHJpdmF0ZQppZiAhIC9iaW4vbXYgL1N5c3RlbS9Wb2x1bWVzL0RhdGEvcHJp' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'dmF0ZSAvcHJpdmF0ZTsgdGhlbgogICAgL2Jpbi9sbiAtcyBTeXN0ZW0vVm9sdW1lcy9EYXRhL3ByaXZhdGUgL3ByaXZhdGUKICAgIC9iaW4vY2hmbGFncyAiJGZsYWdzIiAvU3lzdGVtL1ZvbHVtZXMvRGF0YS9wcml2YXRlCiAgICBleGl0IDEKZmkKL2Jpbi9sbiAtcyAuLi8uLi8uLi9wcml2YXRlIC9TeXN0ZW0vVm9sdW1lcy9EYXRhL3ByaXZhdGUKL2Jpbi9jaGZsYWdzICIkZmxhZ3MiIC9wcml2YXRlCnRlc3QgISAtTCAvcHJpdmF0ZQp0ZXN0ICIkKC91c3IvYmluL3N0YXQgLWYgJyVkOiVpOiVwOiV1OiVnJyAvcHJpdmF0ZSki' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'ID0gIiRpZGVudGl0eSIKdGVzdCAiJCgvdXNyL2Jpbi9zdGF0IC1mICclU2YnIC9wcml2YXRlKSIgPSAiJGZsYWdzIgp0ZXN0ICIkKC91c3IvYmluL3N0YXQgLWYgJyVkOiVpJyAvcHJpdmF0ZSkiID0gIiQoL3Vzci9iaW4vc3RhdCAtTGYgJyVkOiVpJyAvU3lzdGVtL1ZvbHVtZXMvRGF0YS9wcml2YXRlKSIKL3Vzci9iaW4vc3RhdCAtZiAnJU4gJWQ6JWk6JXA6JXU6JWcgJVNmJyAvcHJpdmF0ZSAvU3lzdGVtL1ZvbHVtZXMvRGF0YS9wcml2YXRlCi9iaW4vc3luYwovYmluL2VjaG8gUkFWWU5fUFJJVkFURV9MQVlPVVRfTUlHUkFU' >> /tmp/ravyn-private-layout.b64", "printf '%s' 'SU9OX09LCg==' >> /tmp/ravyn-private-layout.b64", '/usr/bin/base64 -D /tmp/ravyn-private-layout.b64 > /cores/migrate-hfs-private-layout-20261025.sh', '/usr/bin/shasum -a 256 /cores/migrate-hfs-private-layout-20261025.sh', '/bin/sh /cores/migrate-hfs-private-layout-20261025.sh', '/cores/native-home-path-probe', '/bin/sync; /bin/echo RAVYN_AC_LAYOUT_SYNC_OK']
for c in commands:
 if command(c,90):raise RuntimeError("native preparation failed: "+c[:100])
stream.write(b'/sbin/shutdown -h now\r')
a.log.write_bytes(captured)
end=time.monotonic()+a.capture_seconds
sent=set(); active=None; announced=False
while time.monotonic()<end:
 read_once(a.log)
 if not announced and b'RAVYN_SERIAL_ROOT_READY' in captured:
  announced=True; print('serial_shell_ready',flush=True)
 if active and re.search(rb'\nRAVYN_CMD_END:'+active.encode()+rb' code=([0-9]+)\n',bytes(captured[-65536:]).replace(b'\r',b'')):
  print('command_completed='+active,flush=True); active=None
 if announced and active is None:
  try: queue=json.loads(a.queue.read_text())
  except (OSError,json.JSONDecodeError): queue=[]
  for item in queue:
   key=item['id']
   assert re.fullmatch('[a-zA-Z0-9_-]{1,64}',key)
   if key in sent: continue
   command_text="printf '\nRAVYN_CMD_BEGIN:"+key+"\n'; /bin/sh -c "+shlex.quote(item['command'])+"; _ravyn_rc=$?; printf '\nRAVYN_CMD_END:"+key+" code=%s\n' \"$_ravyn_rc\""
   stream.write(command_text.encode()+b'\r'); sent.add(key); active=key
   print('command_sent='+key,flush=True); break
 time.sleep(.02)
stream.close(); a.log.write_bytes(captured)
text=captured.decode('utf-8','replace').replace('\x00','')
print(f'commands={len(commands)} observer_sha256={hashlib.sha256(observer.encode()).hexdigest()} plist_sha256={hashlib.sha256(plist.encode()).hexdigest()} serial_bytes={len(captured)} log={a.log}')
for line in text.replace('\r','\n').splitlines():
 if any(x in line for x in ('RAVYN_IOSURFACE_SESSION','IOSurfaceRoot','RAVYN_SERIAL_ROOT','STACKSHOT','USERSTACK','THREAD tid','SHAREDCACHE','LOGINWINDOW_KICKSTART_EXIT','RAVYN-ABRT-STACK','RAVYN-EXIT','state =','runs =','pid =','getpwuid','IOFramebufferUserClient','IODisplayConnect','AppleDisplay','loginwindow-kickstart-test.sh')): print(line[:500])
