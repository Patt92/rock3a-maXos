from pathlib import Path
import argparse,socket,subprocess,json,re
r=Path(__file__).resolve().parents[2];logs=r/"arm64/logs"
p=argparse.ArgumentParser();p.add_argument("--name",required=True);p.add_argument("--kernel",required=True);p.add_argument("--output",required=True);a=p.parse_args()
names=["_cons_ops_index","_serialmode","_disableConsoleOutput","_gc_enabled","_gc_graphics_boot","_gc_acquired","_gc_desire_text","_gc_initialized","_console_suspended","_vm_initialized","_gc_buffer_size","_gc_buffer_rows","_gc_buffer_columns","_gc_x","_gc_y"]
symbols={}
for line in subprocess.check_output(["llvm-nm","-n",a.kernel],text=True).splitlines():
    x=line.split()
    if len(x)==3 and x[2] in names:symbols[x[2]]=int(x[0],16)
s=socket.socket(socket.AF_UNIX);s.settimeout(5);s.connect(str(logs/(a.name+".qmp.sock")));f=s.makefile("rwb",buffering=0);f.readline()
def call(cmd,args=None):
    req={"execute":cmd}
    if args:req["arguments"]=args
    f.write(json.dumps(req).encode()+b"\n")
    while True:
        row=json.loads(f.readline())
        if "error" in row:raise RuntimeError(row)
        if "return" in row:return row["return"]
call("qmp_capabilities")
result={}
for name,va in symbols.items():
    text=call("human-monitor-command",{"command-line":"xp /1wx "+hex(va-0xfffffff000000000)})
    result[name]={"address":hex(va),"value":int(text.split(":")[-1].strip(),16),"raw":text}
s.close();Path(a.output).write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result,indent=2))
