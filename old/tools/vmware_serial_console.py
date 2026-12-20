"""Interact with the project's VMware COM1 named pipe and preserve raw evidence."""
import argparse, ctypes, json, msvcrt, time
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--pipe',default=r'\\.\pipe\ravynos-console')
p.add_argument('--log',required=True,type=Path)
p.add_argument('--timeout',type=float,default=45)
p.add_argument('--linger',type=float,default=0,help='Keep collecting after commands, including asynchronous shutdown output')
p.add_argument('--char-delay',type=float,default=.02)
p.add_argument('--rx-quiet',type=float,default=0)
p.add_argument('--rx-drain',action='store_true',help='Drain available RX without adding a quiet delay')
p.add_argument('--attach',action='store_true')
p.add_argument('--commands-file',type=Path)
p.add_argument('--prompt',default='root@ravynOS'+chr(36)+' ')
p.add_argument('commands',nargs='*')
a=p.parse_args()
if a.commands_file:
    loaded_commands=json.loads(a.commands_file.read_text())
    if not isinstance(loaded_commands,list) or not all(isinstance(c,str) for c in loaded_commands):
        p.error("commands file must contain a JSON array of command strings")
    a.commands += loaded_commands
end=time.monotonic()+a.timeout
while True:
    try:
        stream=open(a.pipe,'r+b',buffering=0)
        break
    except OSError:
        if time.monotonic()>end:raise
        time.sleep(.2)
handle=ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
peek=ctypes.windll.kernel32.PeekNamedPipe
peek.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong,ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong),ctypes.c_void_p]
peek.restype=ctypes.c_int
with stream, a.log.open('ab') as log:
    def collect(wait_prompt=True,duration=None):
        data=bytearray();deadline=time.monotonic()+(a.timeout if duration is None else duration)
        while time.monotonic()<deadline:
            available=ctypes.c_ulong()
            if not peek(handle,None,0,None,ctypes.byref(available),None):
                raise ctypes.WinError()
            if available.value:
                block=stream.read(min(available.value,65536));data.extend(block);log.write(block);log.flush()
                if wait_prompt and data.endswith(a.prompt.encode()):
                    time.sleep(.1)
                    pending=ctypes.c_ulong()
                    if peek(handle,None,0,None,ctypes.byref(pending),None) and not pending.value:break
            else:time.sleep(.02)
        print(bytes(data).decode('utf-8',errors='replace').replace('\x00',''),flush=True)
        return bytes(data)
    if a.attach:stream.write(b'\r')
    initial=collect()
    if a.prompt.encode() not in initial[-100:]:
        stream.write(b'\r')
        initial=collect()
    if a.prompt.encode() not in initial[-100:]:
        raise TimeoutError("Guest prompt not observed; refusing to send commands")
    for command in a.commands:
        print('SEND:',command,flush=True)
        for byte in command.encode()+b'\r':
            if a.rx_drain:
                available=ctypes.c_ulong()
                if not peek(handle,None,0,None,ctypes.byref(available),None):raise ctypes.WinError()
                if available.value:
                    block=stream.read(min(available.value,65536));log.write(block);log.flush()
            if a.rx_quiet:
                quiet_until=time.monotonic()+a.rx_quiet
                deadline=time.monotonic()+a.timeout
                while time.monotonic()<quiet_until:
                    if time.monotonic()>deadline:raise TimeoutError('Console did not become quiet while sending command')
                    available=ctypes.c_ulong()
                    if not peek(handle,None,0,None,ctypes.byref(available),None):raise ctypes.WinError()
                    if available.value:
                        block=stream.read(min(available.value,65536));log.write(block);log.flush()
                        quiet_until=time.monotonic()+a.rx_quiet
                    else:time.sleep(.005)
            stream.write(bytes([byte]));time.sleep(a.char_delay)
        collect()
    if a.linger > 0:
        collect(False,a.linger)
