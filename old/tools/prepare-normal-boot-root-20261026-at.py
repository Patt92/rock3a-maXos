#!/usr/bin/env python3
# Prepare one isolated image for an observer-free normal boot.
import argparse, base64, ctypes, hashlib, msvcrt, re, time, json, shlex
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--pipe-name',required=True,help='Windows named-pipe name without the \\\\.\\pipe\\ prefix')
p.add_argument('--log',required=True,type=Path)
a=p.parse_args()
pipe=r'\\.\pipe'+'\\'+a.pipe_name
a.log.parent.mkdir(parents=True,exist_ok=True)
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
if command('/sbin/fsck -fy',180):
 if command('/sbin/fsck -fy',180):raise RuntimeError('HFS repair did not converge')
if command('mount -uw /'):raise RuntimeError('root writable mount failed')

# Do not clear the logind/CoreDisplay boot-state files here. The next normal
# boot must demonstrate its own lifecycle. Archive only our three lab jobs.
commands = [
 'stty -echo',
 'test ! -e /cores/startup-observers-at && /bin/mkdir /cores/startup-observers-at',
]
for name in ['com.ravynos.lab.graphical-gate-observer.plist', 'com.ravynos.lab.loginwindow-kickstart-test.plist', 'com.ravynos.lab.windowserver-sample-20261022-w.plist']:
 path='/Library/LaunchDaemons/'+name
 commands.append('test -f '+path+' && test ! -L '+path+' && test "$(/usr/bin/stat -f %u '+path+')" = 0 && /bin/mv '+path+' /cores/startup-observers-at/')
commands += [
 '/usr/bin/shasum -a 256 /cores/startup-observers-at/*.plist',
 '/bin/ls -l /Library/LaunchDaemons/com.ravynos.lab*',
 '/usr/bin/stat -f "%N %Su %z" /private/var/run/com.apple.logind.didRunThisBoot /tmp/.CoreDisplayIOFBOpenInfo',
 '/usr/sbin/nvram "IONVRAM-SYNCNOW-PROPERTY=IONVRAM-SYNCNOW-PROPERTY"',
 '/bin/sync',
]
for c in commands:
 status=command(c,90)
 if status and not c.startswith('/usr/bin/stat '):raise RuntimeError('image preparation failed: '+c)
stream.write(b'/bin/sync; /sbin/shutdown -h now\r')
end=time.monotonic()+180
while b'CPU halted' not in captured:
 if time.monotonic()>end:raise TimeoutError('native image-preparation halt did not complete')
 read_once();time.sleep(.02)
a.log.write_bytes(captured)
stream.close()
print('NORMAL_BOOT_IMAGE_PREPARED native_fsck=0 observers_archived=3 boot_state_untouched=1 cpu_halted=1',flush=True)
