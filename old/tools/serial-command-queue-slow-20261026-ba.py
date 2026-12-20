"""Persistent local VM serial log and resumable, CR-normalized command queue."""
import argparse,ctypes,json,msvcrt,re,shlex,time
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--pipe-name',required=True)
p.add_argument('--log',required=True,type=Path)
p.add_argument('--queue',required=True,type=Path)
p.add_argument('--capture-seconds',type=int,default=1200)
p.add_argument('--wait-for-pipe',action='store_true',help='Wait up to120 seconds for a VM that has not started yet')
p.add_argument('--recover-singleuser',action='store_true')
p.add_argument('--continue-multiuser',action='store_true',help='Exit an already prepared single-user shell, then wait for the new multiuser serial shell')
a=p.parse_args()
pipe=r'\\.\pipe'+'\\'+a.pipe_name
if a.wait_for_pipe:
 stream=None
 for _ in range(600):
  try: stream=open(pipe,'r+b',buffering=0);break
  except OSError:time.sleep(.2)
 if stream is None:raise TimeoutError('serial pipe did not appear within120 seconds')
else:
 stream=open(pipe,'r+b',buffering=0)
def write_paced(payload):
 # Drain console output during transmission to avoid named-pipe backpressure.
 for offset in range(0,len(payload),4):
  stream.write(payload[offset:offset+4])
  until=time.monotonic()+.04
  while time.monotonic()<until:
   count=ctypes.c_ulong()
   if not peek(handle,None,0,None,ctypes.byref(count),None):raise ctypes.WinError()
   if count.value:
    block=stream.read(min(count.value,65536));data.extend(block)
    with a.log.open('ab',buffering=0) as sink:sink.write(block)
   time.sleep(.002)

handle=ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
peek=ctypes.windll.kernel32.PeekNamedPipe
peek.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong,ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong),ctypes.c_void_p]
peek.restype=ctypes.c_int
a.log.parent.mkdir(parents=True,exist_ok=True)
data=bytearray(a.log.read_bytes() if a.log.exists() else b'')
ready=not (a.recover_singleuser or a.continue_multiuser) and b'RAVYN_SERIAL_ROOT_READY' in data
ready_offset=len(data) if (a.continue_multiuser or a.recover_singleuser) else 0
if a.continue_multiuser and a.recover_singleuser: raise ValueError('choose one transition mode')
sent=set(x.decode() for x in re.findall(rb'\nRAVYN_CMD_END:([a-zA-Z0-9_-]+) code=[0-9]+\n',bytes(data).replace(b'\r',b'')))
active=None
if a.recover_singleuser:
 stream.write(b'\x03\x15\r\n')
 time.sleep(.3)
 write_paced(b"printf '\\nRAVYN_SERIAL_ROOT_READY\\n'\r")
if a.continue_multiuser:
 write_paced(b'exit\r')
 print('singleuser_exit_sent',flush=True)
deadline=time.monotonic()+a.capture_seconds
with a.log.open('ab',buffering=0) as output:
 while time.monotonic()<deadline:
  n=ctypes.c_ulong()
  if not peek(handle,None,0,None,ctypes.byref(n),None): raise ctypes.WinError()
  if n.value:
   block=stream.read(min(n.value,65536));output.write(block);data.extend(block)
  tail=bytes(data[-131072:]).replace(b'\r',b'')
  if not ready and b'RAVYN_SERIAL_ROOT_READY' in bytes(data[ready_offset:]).replace(b'\r',b''):
   ready=True;print('serial_shell_ready',flush=True)
  if active:
   m=re.search(rb'\nRAVYN_CMD_END:'+active.encode()+rb' code=([0-9]+)\n',tail)
   if m:
    print('command_completed='+active+' exit='+m.group(1).decode(),flush=True)
    active=None
  if ready and active is None:
   try: queue=json.loads(a.queue.read_text())
   except (OSError,json.JSONDecodeError): queue=[]
   for item in queue:
    key=item['id'];assert re.fullmatch('[a-zA-Z0-9_-]{1,64}',key)
    if key in sent: continue
    command="_rk="+key+"; printf '\\nRAVYN_CMD_BEGIN:%s\\n' $_rk; ( "+item['command']+" ); _rc=$?; printf '\\nRAVYN_CMD_END:%s code=%s\\n' $_rk $_rc $_rk $_rc $_rk $_rc"
    write_paced(command.encode()+b'\r');sent.add(key);active=key
    print('command_sent='+key,flush=True);break
  time.sleep(.04)
stream.close()
print('serial_capture_complete bytes='+str(len(data)),flush=True)
