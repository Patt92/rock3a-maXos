#!/usr/bin/env python3
import json,subprocess,argparse,socket,time
from pathlib import Path
r=Path(__file__).resolve().parents[2];p=argparse.ArgumentParser();p.add_argument('--probe',required=True);p.add_argument('--name',required=True);a=p.parse_args();logs=r/'arm64/logs';m=json.loads((logs/(a.probe+'.json')).read_text());cmd=m['command'];cmd=list(cmd);di=cmd.index('-d');del cmd[di:di+2];di=cmd.index('-D');del cmd[di:di+2];i=cmd.index('-qmp');del cmd[i:i+2];cmd=[x.replace(str(logs/a.probe),str(logs/a.name)) for x in cmd]
ss=socket.socket();ss.bind(('127.0.0.1',0));port=ss.getsockname()[1];ss.close();cmd+=['-gdb','tcp:127.0.0.1:'+str(port)]
script=logs/(a.name+'.gdb');script.write_text('''set architecture aarch64
set pagination off
target remote 127.0.0.1:'''+str(port)+'''
info registers x0 x1 x2 x3 x19 x20 x21 x22 x23 x24 x25 x26 x27 x28 x29 x30 sp pc cpsr
python
fp=int(gdb.parse_and_eval('$x29')) & ((1<<64)-1)
for i in range(20):
 try:
  data=bytes(gdb.selected_inferior().read_memory(fp,16));n=int.from_bytes(data[:8],'little');lr=int.from_bytes(data[8:],'little');print('FRAME',i,hex(fp),hex(lr));
  if n<=fp or n-fp>0x100000:break
  fp=n
 except Exception as e:
  print(e);break
end
detach
''')
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
try:
 time.sleep(2);v=subprocess.run(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(script)],capture_output=True,text=True,timeout=10);txt=v.stdout+v.stderr;(logs/(a.name+'-gdb.txt')).write_text(txt);print(txt)
 addrs=[l.split()[-1] for l in txt.splitlines() if l.startswith('FRAME')];print(subprocess.check_output(['/usr/bin/llvm-addr2line','-f','-e',str(r/'arm64/build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837.unstripped')]+addrs,text=True))
finally:
 child.terminate()
 try:child.wait(timeout=3)
 except subprocess.TimeoutExpired:child.kill();child.wait()