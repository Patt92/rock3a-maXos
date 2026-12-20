#!/usr/bin/env python3
"""Re-run captured QEMU command, break before first kernel panic, bounded."""
import json,subprocess,argparse,socket
from pathlib import Path
r=Path(__file__).resolve().parents[2];p=argparse.ArgumentParser();p.add_argument('--probe',required=True);p.add_argument('--name',required=True);a=p.parse_args();logs=r/'arm64/logs';m=json.loads((logs/(a.probe+'.json')).read_text());cmd=m['command'];cmd=list(cmd);di=cmd.index('-d');del cmd[di:di+2];di=cmd.index('-D');del cmd[di:di+2];qmp=cmd.index('-qmp');del cmd[qmp:qmp+2]
# Keep every captured device/kernel address but use separate evidence files.
cmd=[x.replace(str(logs/a.probe),str(logs/a.name)) for x in cmd]
ss=socket.socket();ss.bind(('127.0.0.1',0));port=ss.getsockname()[1];ss.close()
cmd+=['-S','-gdb','tcp:127.0.0.1:'+str(port)]
k=r/'arm64/build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837.unstripped'
nm=subprocess.check_output(['/usr/bin/llvm-nm','-n',str(k)],text=True);syms={l.split()[-1]:int(l.split()[0],16) for l in nm.splitlines() if len(l.split())==3}
gdb=['/usr/sbin/gdb','-q','-nx','-batch','-ex','set architecture aarch64','-ex','set pagination off','-ex','target remote 127.0.0.1:'+str(port),'-ex','hbreak *'+hex(syms['_panic']),'-ex','hbreak *'+hex(syms['_panic_with_options']),'-ex','continue','-ex','info registers x0 x1 x2 x3 x29 x30 sp pc cpsr','-ex','x/s $x0','-ex','x/s $x3','-ex','x/48gx $sp','-ex','bt']
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
try:
 import time
 sock=logs/(a.name+'.gdb.sock');end=time.monotonic()+3
 time.sleep(.2)
 result=subprocess.run(gdb,capture_output=True,text=True,timeout=20);out=result.stdout+result.stderr;(logs/(a.name+'-gdb.txt')).write_text(out);print(out[-9000:])
finally:
 child.terminate()
 try:child.wait(timeout=3)
 except subprocess.TimeoutExpired:child.kill();child.wait()