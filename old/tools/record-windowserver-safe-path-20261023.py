from pathlib import Path
import hashlib,json,re,shutil,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
name='monterey-iosurface302-cache-audit-20261023-t'
log=w/'logs'/(name+'-serial.raw');text=log.read_text(errors='replace')
report={'profile':name,'normal_kernel_boot':True,'windowserver_option':'-x','kernel_safeboot':0,'avx1':1,'avx2':1,'monterey_desktop_accepted':False,'files':{},'observations':{'surface_pass_count':text.count('IOSURFACE_NATIVE_PASS '),'task_token_pass_count':text.count('TASK_IDENTITY_NATIVE_PASS failures=0'),'windowserver_sigsegv':len(re.findall('name=WindowServer signal=11 ',text))},'cache_probe':[]}
for line in text.splitlines():
 if line.startswith(('CACHE_LAYOUT','CACHE_FILE','CACHE_REGION','CACHE_READ','LIBRARY_','CACHE_WORDS remote_pid=774','CACHE_WORDS local_pid=')):report['cache_probe'].append(line)
for p in (w/'logs').glob(name+'*'):
 if p.is_file():shutil.copy2(p,r/'logs'/p.name);report['files'][p.name]={'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
disk=w/'vmware/monterey-actual-root-cachepath'/('monterey-root-'+name+'.vmdk')
result=subprocess.run(['qemu-img','check',str(disk)],capture_output=True,text=True);assert result.returncode==0;report['disk_check']=result.stdout.strip()
note='''

### 2026-10-23 — Keep AVX; native WindowServer safe-display option isolates a later fault

Exact SkyLight _SLXServer decompilation recognizes the executable option -x and sets its real gServerRunningInSafeMode before WSInitialize. This is an Apple process option, distinct from the kernel -x safe boot which suppresses diagnostic LaunchDaemons. SkyLight also checks that state in CGXInitializeGL and its compositor setup. The actual Apple libraries/executables remain unchanged. Full REA evidence is in logs/monterey-windowserver-safe-option-rea-20261023.json.

Fresh normal-boot T uses the original AVX-capable O kernel/cache and adds -x only to WindowServer's ProgramArguments in this disposable root, preserving the original plist under cores. The launchd job readback confirms -daemon and -x. Native sysctls report kern.safeboot=0, AVX1=1 and AVX2=1. Both real IOSurface and task-token tests pass in single-user and multiuser. Read-only IORegistry proves VirtualSMC and AppleSMC active. Earlier S/T serial clients attached after some early boot output; absence of a DSMOS log line in those truncated captures is not proof DSMOS failed. V attaches before VM start and explicitly captures DSMOS has arrived.

T still has no login UI or desktop and WindowServer still crashes. Its first recorded main-thread read fault is at runtime 0x7ff8896a76dc with slide 0x86aa000, giving preferred 0x7ff880ffd6dc (correcting the earlier 0x7ff881ffd6dc arithmetic). Both fall inside the genuine cache's RO LINKEDIT mapping; neither address alone establishes a bad pointer. Static dyld assembly at offset 0x34d66 is findClosestSymbol's nlist type-byte load and matches the recorded instruction-address suffix/operand; the first process's dyld base was not independently captured, so that particular symbolication remains an inference.

Native cache-layout probe reads four RO metadata locations, reports real read-only protections and byte-for-byte equality with the matching on-disk x86_64h cache. Its three detailed metadata locations were 16 MiB above the actual first fault and must not be described as direct reads of that exact page. In separate child processes, genuine dlopen/dlsym of QuartzCoreVersionNumber and CGLQueryRendererInfo succeeds with exit 0. This is library loading, not renderer or application acceptance.

A separate genuine READ task capability sampled live WindowServer PID774 immediately after launchctl kickstart -p: dyld base 0x101af9000, main image 0x100505000. An actual read of preferred 0x7ff880ffd6d8 succeeds in WindowServer and returns the same four words as the independent local process and PID1. Thus a permanently missing cache mapping is disproved at that observation. WindowServer later crashes anyway. Current diagnostic next step captures the initial failed user vm_fault and actual Mach error before exception handlers obscure the first boundary; it does not change mappings or protections.

The opt-in ravyn_faulttrace=1 kernel compiles and prelinks with the same real IOSurface/graphics/SMC dependencies. Kernel a49ee877fa55a89e3166b6803655a2a07b277f8c5a5ec2a877478d653e2a0882; cache 7cd5a1e53c21e6bd0b9c4c0d9a1d4fd8524744da9aefe0063171e2bca4073043. CPU sources exactly match the pre-SSE2 snapshots, and were explicitly touched to rebuild objects after snapshot restoration. Fresh normal-boot V retains AVX1/AVX2=1, uses only WindowServer's process -x, captures DSMOS startup and repeats native surface/task passes; the first fault trace is pending. No AVX-disabled configuration is accepted.

Also repaired serial setup reliability: numbered exit acknowledgements replace prompt-at-tail guesses; literal shell newline escapes and disabled interactive history handle background PID expansion; startup waits for the actual single-user shell before transmitting setup. The interrupted T uploads were safely resumed and native hashes/tests were rerun; T was synced, stopped, and qemu-img check passes. The original historical installer is retained, while the factory contains the corrected helper and explicit --windowserver-safe-mode option. Preserved Catalina/U are untouched. No subagents. Goal active; desktop, application interaction, packaging and final alternative-DE phase remain open.
'''
notes=r/'NOTES.md';assert '### 2026-10-23 — Keep AVX; native WindowServer safe-display option' not in notes.read_text()
prior=notes.read_text().replace('first S fault is in dynamic-loader code reading preferred 0x7ff881ffd6dc','first S fault is in dynamic-loader code reading preferred 0x7ff880ffd6dc')
notes.write_text(prior+note);shutil.copy2(notes,w/'NOTES.md')
for base in [r,w]:(base/'logs/monterey-windowserver-safe-path-20261023.json').write_text(json.dumps(report,indent=2)+'\n')
shutil.copy2(w/'tools/record-windowserver-safe-path-20261023.py',r/'tools/record-windowserver-safe-path-20261023.py')
print(json.dumps(report['observations']))
