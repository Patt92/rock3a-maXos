from pathlib import Path
import json,hashlib,shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');x=r/'src/ravynos/Kernel/xnu';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
profile=a/'images/arm-bigsur-shell-01';m=json.loads((profile/'inputs.json').read_text());kernel=a/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837';assert sha(kernel)==m['kernel_sha256'];shutil.copy2(Path(str(kernel)+'.unstripped'),profile/'kernel.arm64.unstripped');shutil.copy2(a/'logs/kernel-build.log',a/'logs/kernel-build-bigsur-shell-01.log')
runs=[]
for name in ['arm-bigsur-child-09','arm-bigsur-child-09-cold-b','arm-bigsur-repeat-02','arm-bigsur-shell-01','arm-bigsur-shell-01-cold-b','arm-pauth-native16k-01','pi5-native16k-01']:
 p=a/'logs'/(name+'.json');d=json.loads(p.read_text());u=d['uart'];assert 'panic(' not in u
 if 'shell' in name:assert all(t in u for t in ['RAVYN APPLE BASH VERSION=3.2.57','RAVYN APPLE EXTERNAL ECHO','RAVYN APPLE SHELL COMPLETE','child wait status=0x0000'])
 if 'repeat' in name:assert u.count('RAVYN APPLE BIG SUR ECHO EXECUTED')==3 and u.count('child wait status=0x0000')==3
 if 'pauth-native' in name:assert 'RAVYN PAUTH: IA/IB/DA/DB round trips and tamper rejection; GA determinism passed' in u
 runs.append({'name':name,'report_sha256':sha(p),'elapsed_seconds':d['elapsed_seconds'],'cpu':d['inputs']['cpu'],'kernel_sha256':d['inputs']['kernel_sha256'],'qemu_exit':d['qemu_exit'],'heartbeat_count':u.count('RAVYN ARM USERSPACE: tick')})
# Read back payloads from a scratch copy, preserving the accepted boot inputs.
readback=a/'build/bigsur-readback';readback.mkdir(exist_ok=True);copy=readback/'root.hfs';assert not copy.exists();shutil.copyfile(profile/'ramdisk.img',copy);tool=str(a/'build/libdmg-hfsplus/hfs/hfsplus');payload=[]
for rel in ['bin/echo','bin/bash','bin/sh','bin/ls','bin/cat','usr/lib/dyld','System/Library/dyld/dyld_shared_cache_arm64e']:
 dst=readback/rel.replace('/','_');subprocess.run([tool,str(copy),'extract','/'+rel,str(dst)],check=True);original=a/'build/bigsur-base'/rel;assert sha(dst)==sha(original);payload.append({'path':'/'+rel,'sha256':sha(original),'bytes':original.stat().st_size,'root_readback_matches':True})
patches=[('arm-task-before-generic-pauth.h','osfmk/arm/task.h'),('arm-machine-task-before-generic-pauth.c','osfmk/arm64/machine_task.c'),('arm-exec-before-generic-pauth.c','bsd/kern/kern_exec.c'),('arm-return-before-generic-pauth.s','osfmk/arm64/locore.s'),('arm-grade-before-generic-pauth.c','bsd/dev/arm/kern_machdep.c'),('sleh-before-pauth-fault.c','osfmk/arm64/sleh.c'),('mach-loader-before-arm-dyld-trace.c','bsd/kern/mach_loader.c'),('arm-init-before-user-counter.c','osfmk/arm/arm_init.c'),('vm-shared-region-before-generic-pauth.c','osfmk/vm/vm_shared_region.c'),('vm-shared-region-before-generic-pauth.h','osfmk/vm/vm_shared_region.h'),('pmap-before-zero-pa-remove.c','osfmk/arm/pmap.c'),('proc-reg-before-bcm-native16k.h','osfmk/arm/proc_reg.h')]
combined=''
for before,rel in patches:
 combined+=subprocess.run(['diff','-u','--label','a/'+rel,'--label','b/'+rel,str(a/'build/source-before'/before),str(x/rel)],capture_output=True,text=True).stdout
(a/'docs/bigsur-arm64-reference.patch').write_text(combined)
report={'status':'PASS first unmodified Apple Big Sur ARM64 command-line userspace on PAuth-capable QEMU reference CPU; overall goal incomplete','version':'11.6','build':'20G165','kernel_sha256':m['kernel_sha256'],'unstripped_sha256':sha(profile/'kernel.arm64.unstripped'),'ramdisk_sha256':sha(profile/'ramdisk.img'),'scope':'QEMU neoverse-v1 using partial core-model peripheral map, 8GiB, cpus=1; NOT Cortex-A76/Pi5 Apple-userspace acceptance','payload':payload,'runs':runs,'source_patch_sha256':sha(a/'docs/bigsur-arm64-reference.patch'),'download':json.loads((a/'downloads/bigsur-11.6-20G165/BaseSystem-extraction.json').read_text()),'rea_dyld_evidence':'ev_7dbfac7cb6bbb98ee552acf860be22d6c4f0b3642657f9fe40d80bdd0ff7cb1e','verified':['Apple echo exits0 across cold boots','three Apple echo children reuse cache and exit0','IB-signed pointer survives fork in child and parent','Apple Bash reports3.2.57, arithmetic42, external echo and ls, script complete, exits0 across two cold boots','unmodified payload bytes confirmed by HFS root readback','IA/IB/DA/DB authentication roundtrip and tamper checks, GA determinism','native16KiB tables and 47-bit address ABI preserve A76 own diagnostic PID1'],'limitations':['Pi5 Cortex-A76 lacks PAuth; no unmodified Apple arm64e execution on Pi5 CPU or hardware','current native16k kernel does not boot Pi3 A53 control; use retained pre-native4k checkpoint for that control','only one active Darwin CPU','PID1 remains our static diagnostic launcher, not Apple launchd','scripted Bash, not yet interactive input acceptance','no Apple GUI/apps/framework rendering or full service environment','per-process key isolation and exec rekey implementation need broader stress/negative tests','FPAC fault-to-user-exception handler added; dedicated non-PID1 FPAC negative acceptance still pending','source bootstrap crypto provider still limited and external reseed component absent','full IPSW hash/signature not verified; streamed member ZIP CRC and DMG/filesystem parsing succeeded'],'next':['interactive Apple shell via serial transport','more pthread/process/VM and PAuth key lifecycle tests','real Apple launchd service environment','distinct legacy4k/Pi5-native16k build profiles','Pi5 software arm64e translation/emulation approach','SMP, native board storage/peripherals, GUI later']}
(a/'logs/bigsur-arm64-userspace-acceptance.json').write_text(json.dumps(report,indent=2)+'\n')
summary='''## Big Sur ARM64 Apple userspace checkpoint - 2026-10-28

Unmodified Apple Big Sur 11.6 / 20G165 dyld, arm64e shared cache, echo and Bash now execute on the Darwin19.6 kernel in a separate PAuth-capable QEMU neoverse-v1 reference profile. Echo exits0 on two cold boots; a three-child run exits0 each time and verifies an IB-signed pointer survives fork in both parent and child. Apple Bash3.2.57 runs arithmetic42, external Apple echo and ls /bin, prints SHELL COMPLETE and exits0 on two cold boots. PID1 remains our static diagnostic launcher and keeps ticking after reaping the real Apple processes. This is genuine Apple command-line userspace execution, NOT an Apple launchd boot, desktop, interactive-shell acceptance, or Pi5 CPU/hardware support.

The Cortex-A76 core model lacks PAuth (ISAR1=0000000000100001). Initial unmodified echo correctly returned EBADARCH86. Added opt-in ravyn_arm64e=1 gated by real instruction/generic PAuth capability, process-independent IA/DA keys, task-owned IB/DB/GA keys with fork inheritance and exec renewal, per-EL0-return restoration, and architectural HCR.API/APK in reference handoff. IA/IB/DA/DB roundtrip/tamper and GA determinism checks pass in the real guest. QEMU max's FPAC tamper exception exposed a missing user-exception case; handler added, dedicated child negative acceptance remains open.

Mapped-cache faults identified three real ABI gaps: arm64e subtype must select a separate shared region; dynamically created slide contexts must preserve authentication metadata; v3 authenticated rebases must be signed for user-mode keys, with address/diversity modifiers. Implemented IA/DA shared-cache signing with privileged key/control save/restore and IRQ masking; unsupported process-dependent B-key cache rebases return a real error. Then allowed EL0 architectural counter reads (CNTVOFF0, real54MHz counter) while keeping timer programming privileged. Finally libobjc's47bit pointer-stripping mask exposed the old38bit/4KiB table geometry. BCM bring-up now uses native16KiB,47bit tables; A76 own diagnostic PID1 still passes. Current native16KiB image fails early on Pi3 A53; keep pre-native4KiB image arm-bigsur-child-08 (kernel c6bc82..., matching symbols) for that control and implement distinct build profiles later.

Also fixed ARM pmap removal of invalid PTEs on physical RAM starting0: explicitly require a valid descriptor before treating extracted PA0 as a managed mapping. This resolved child-exit kernel panics; the pre-native4K Pi3 control pi3-zero-pa-fix-01 reached PID1. No PV assertion was suppressed. Native16K Pi3 attempt is not accepted.

Input Apple BaseSystem streamed directly from Apple UniversalMac11.6 restore IPSW; ZIP member CRC passes, full IPSW hash/signature not verified. Seven extracted Apple binaries/cache in the accepted HFS root read back with exact original hashes. REA dyld overview evidence ev_7dbfac7cb6bbb98ee552acf860be22d6c4f0b3642657f9fe40d80bdd0ff7cb1e; shell/header/disassembly/runtime observations also come from ordinary LLVM/7z/QEMU tools. Download/provenance and source patch are saved. No Apple executable/cache byte patches, PAuth bypass, unlocked VMware, or x64 disk changes.

Accepted kernel ac1c4f5c0ab1250d7700d772986bb3ae57d347eba602b645d67c803204614754. Accepted profile arm64/images/arm-bigsur-shell-01 with matching symbols; logs arm-bigsur-shell-01 and arm-bigsur-shell-01-cold-b; report arm64/logs/bigsur-arm64-userspace-acceptance.json. Full instructions/limitations ARM-BIGSUR.md. Overall goal incomplete. Next: interactive shell, broader process/thread/key-lifecycle correctness, real Apple launchd, separate4K/16K targets, then Pi5 software arm64e support, SMP/peripherals and GUI. X64-REMAINING unchanged.
'''
for p in [r/'NOTES.md',r/'PLAN.md']:
 with p.open('a') as f:f.write('\n\n'+summary)
(a/'ARM-BIGSUR.md').write_text('# Big Sur ARM64 userspace\n\n'+summary+'''
Replay the accepted scripted shell on a fresh QEMU instance:

```sh
python3 /mnt/build/ravynOS/arm64/tools/run-pi3-probe.py --name UNIQUE --image-dir /mnt/build/ravynOS/arm64/images/arm-bigsur-shell-01 --handoff handoff.img --boot-args boot-args.bin --seconds 15
```

The CPU override is recorded in inputs.json and passed by the runner. This is a neoverse-v1 reference CPU, never a Pi5 CPU acceptance. For new profiles use prepare-pi3-kernel.py --board pi5-core --reference-cpu neoverse-v1 --arm64e-reference plus --ramdisk PATH and a new --name. Keep the accepted input directory immutable. Current default build-kernel.py build produces the native16KiB BCM development kernel; a legacy4KiB target still needs its own profile. The source overlay docs/bigsur-arm64-reference.patch is against the prior diagnostic checkpoint, not clean upstream ravynOS.

Payload acquisition tools inspect-bigsur-ipsw.py/fetch-bigsur-base.py preserve Apple URL/range/CRC/hash metadata. BaseSystem extraction used 7z, and host HFS tools built under this workspace staged the unchanged payloads. Runtime root construction scripts build-bigsur-child.py, build-bigsur-repeat.py and build-bigsur-shell.py record the exact static diagnostic launcher sources. They are checkpoint scripts that refuse existing output media. Earlier failure candidates and logs remain available for causal comparison.

Passing Bash -c is a command-line compatibility milestone. It does not prove full POSIX, all Mach interfaces, pthread/workqueue behavior under stress, a secure general arm64e implementation, real launchd/service startup, GUI frameworks, native Pi5 devices, or physical hardware boot.
''')
for name in ['README.md','ARM-RUNTIME.md','PI5-CORE.md']:
 p=a/name;p.write_text('> Current: unmodified Apple Big Sur Bash/echo/ls pass on a PAuth-capable reference CPU. See ARM-BIGSUR.md and logs/bigsur-arm64-userspace-acceptance.json. Pi5 A76 still runs only our diagnostic init; native16KiB Pi3 is not accepted. Earlier checkpoints below are historical.\n\n'+p.read_text())
# Mirror documentation, tools, bounded logs, payload manifests and one accepted profile.
for name in ['PLAN.md','NOTES.md']:shutil.copy2(r/name,w/name)
for folder in ['tools','docs','logs']:
 dest=w/'arm64'/folder;dest.mkdir(parents=True,exist_ok=True)
 for src in (a/folder).iterdir():
  if src.is_file() and src.suffix!='.sock' and src.stat().st_size<20*1024*1024:shutil.copy2(src,dest/src.name)
for name in ['README.md','ARM-RUNTIME.md','PI5-CORE.md','ARM-BIGSUR.md']:shutil.copy2(a/name,w/'arm64'/name)
dest=w/'arm64/downloads/bigsur-11.6-20G165';dest.mkdir(parents=True,exist_ok=True)
for src in (a/'downloads/bigsur-11.6-20G165').iterdir():
 if src.is_file() and src.stat().st_size<20*1024*1024:shutil.copy2(src,dest/src.name)
dest=w/'arm64/images/arm-bigsur-shell-01';dest.mkdir(parents=True,exist_ok=True)
for src in profile.iterdir():
 if src.is_file():shutil.copy2(src,dest/src.name);assert sha(src)==sha(dest/src.name)
print(json.dumps({'status':'saved, readback verified and mirrored','kernel':m['kernel_sha256'],'runs':len(runs),'payload_files_verified':len(payload)},indent=2))