from pathlib import Path
import re,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
s=(w/'logs/monterey-render-server-ports-20261024-y-serial.raw').read_text().replace('\r','')
a=s.rfind('RAVYN_CMD_BEGIN:loginwindow_actual_startup_caller_y\n');b=s.find('RAVYN_CMD_END:loginwindow_actual_startup_caller_y code=',a)
assert a>=0 and b>a,'capture not complete'
chunks={int(a,16):bytes.fromhex(b) for a,b in re.findall(r'LW_START_CODE offset=0x([0-9a-f]+) bytes=([0-9a-f]+)',s[a:b])}
assert sorted(chunks)==[0x6300+i*32 for i in range(64)]
p=r/'build/loginwindow-caller-runtime-20261024-y.bin';p.write_bytes(b''.join(chunks[k] for k in sorted(chunks)))
cmd=['objdump','-D','-b','binary','-m','i386:x86-64','--adjust-vma=0x100006300','--start-address=0x1000066d0','--stop-address=0x1000067b0',str(p)]
result=subprocess.run(cmd,capture_output=True,text=True);print(result.stdout[:12000]);print(result.stderr[:1000])
(r/'logs/loginwindow-caller-runtime-20261024-y.asm').write_text(result.stdout)
binary=r/'build/monterey-loginwindow-analysis-20261023/loginwindow'
result=subprocess.run(['llvm-objdump','--macho','--indirect-symbols',str(binary)],capture_output=True,text=True)
(r/'logs/loginwindow-indirect-symbols-20261024.txt').write_text(result.stdout)
for line in result.stdout.splitlines():
 if any(name in line for name in ('hold_on_real_loginwindow','usleep','sysctl','CFPreferences','getppid')):print(line)
raise SystemExit(result.returncode)
