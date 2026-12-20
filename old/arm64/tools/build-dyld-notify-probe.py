#!/usr/bin/env python3
"""Build only the standalone ARM64 dyld notification test; never run QEMU."""
from pathlib import Path
import argparse, hashlib, json, os, re, subprocess
r=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser()
p.add_argument("--name",default="dyld-notify-probe-01")
args=p.parse_args()
assert re.fullmatch(r"[A-Za-z0-9_-]+",args.name)
out=r/"arm64/build"/args.name
out.mkdir(exist_ok=False)
source=r/"arm64/tools/dyld-notify-probe.c"
obj=out/"probe.o"
binary=out/"probe"
compile=["/usr/bin/clang","-target","aarch64-apple-darwin19.6",
         "-mcpu=cortex-a53","-mgeneral-regs-only","-ffreestanding",
         "-fno-stack-protector","-fno-builtin","-O2","-Wall","-Wextra",
         "-Werror","-c",str(source),"-o",str(obj)]
env=os.environ.copy()
env["LD_LIBRARY_PATH"]=str(r/"build/host/lib")+":"+str(r/"build/Toolchains/Default.xctoolchain/usr/lib")
link=[str(r/"build/Toolchains/Default.xctoolchain/usr/bin/ld64"),
      "-arch","arm64","-static","-e","_start","-segalign","0x4000",
      "-pagezero_size","0x4000","-o",str(binary),str(obj)]
for cmd in (compile,link):
    subprocess.run(cmd,env=env,check=True)
dis=subprocess.run(["/usr/bin/llvm-objdump","--disassemble",str(binary)],
                   capture_output=True,text=True,check=True)
(out/"probe-disassembly.txt").write_text(dis.stdout)
meta={"status":"standalone guest test built; runtime pending",
      "source":str(source),"source_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),
      "binary":str(binary),"binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
      "commands":[compile,link]}
(out/"build.json").write_text(json.dumps(meta,indent=2)+"\n")
print(json.dumps(meta,indent=2))
