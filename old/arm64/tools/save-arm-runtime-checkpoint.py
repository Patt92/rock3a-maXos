from pathlib import Path
import json,hashlib,subprocess,shutil
r=Path('/mnt/build/ravynOS');a=r/'arm64';w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
profile=a/'images/pi5-init-checked-03';m=json.loads((profile/'inputs.json').read_text());kernel=a/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837'
assert sha(kernel)==m['kernel_sha256']
shutil.copy2(Path(str(kernel)+'.unstripped'),profile/'kernel.arm64.unstripped')
shutil.copy2(a/'logs/kernel-build.log',a/'logs/kernel-build-pi5-init-checked-03.log')
# Refresh reviewable patches after the final PAN-register mask correction.
for before,after,name in [
 ('copyio-before-runtime-pan.c','src/ravynos/Kernel/xnu/osfmk/arm64/copyio.c','arm-runtime-pan-copyio.patch'),
 ('arm_init-before-runtime-pan.c','src/ravynos/Kernel/xnu/osfmk/arm/arm_init.c','arm-runtime-pan-init.patch'),
 ('KernelConfigTables-before-hfs.cpp','src/ravynos/Kernel/xnu/iokit/KernelConfigTables.cpp','arm-hfs-personality.patch')]:
 (a/'docs'/name).write_text(subprocess.run(['diff','-u',str(a/'build/source-before'/before),str(r/after)],capture_output=True,text=True).stdout)
runs=[]
for name in ['pi5-init-checked-03-cold-a','pi5-init-checked-03-cold-b']:
 p=a/'logs'/(name+'.json');d=json.loads(p.read_text());u=d['uart'];required=['28 known-answer checks passed','real function table registered','RAVYN ARM HFS: real filesystem registered','hfs: mounted RavynARMRoot','getpid=1; open/dup2/write/gettimeofday/EFAULT passed']
 assert all(x in u for x in required) and 'panic(' not in u
 ticks=u.count('RAVYN ARM USERSPACE: tick');assert ticks>=8
 assert d['kernel_state']['_mem_size'].find('0000000200000000')>=0
 runs.append({'name':name,'sha256':sha(p),'elapsed_seconds':d['elapsed_seconds'],'heartbeat_count':ticks,'timer_irqs':d['kernel_state']['_ravyn_gic_timer_irqs'],'qemu_exit':d['qemu_exit']})
provenance={}
for name in ['libtomcrypt','hfsprogs','libdmg-hfsplus']:
 src=a/'src'/name;diff=subprocess.check_output(['git','-C',str(src),'diff','--binary']);patch=a/'docs'/(name+'-host-source.patch');patch.write_bytes(diff)
 provenance[name]={'commit':subprocess.check_output(['git','-C',str(src),'rev-parse','HEAD'],text=True).strip(),'origin':subprocess.check_output(['git','-C',str(src),'remote','get-url','origin'],text=True).strip(),'source_patch_sha256':sha(patch)}
report={'status':'PASS: partial Pi5-core single-core Darwin19 ARM64 kernel + own static diagnostic PID1; overall project incomplete','kernel_sha256':m['kernel_sha256'],'unstripped_sha256':sha(profile/'kernel.arm64.unstripped'),'ramdisk_sha256':sha(profile/'ramdisk.img'),'init_sha256':sha(a/'build/init-probe'),'runs':runs,'provenance':provenance,'verified':['real pthread registration and BSD initialization','28 independent crypto KAT checks in guest','real HFS+ RAM-disk root mount','devfs mount','ARM64 Mach-O PID1 execution','getpid/open/dup2/write/gettimeofday','unmapped-user-pointer EFAULT recovery','select timed waits and repeated user-mode heartbeat','8GiB memory and real timer IRQs'],'limitations':['partial Pi5 core model only, no real Pi5 hardware','one active Darwin CPU','own diagnostic init, not Apple launchd/dyld/macOS userspace','no GUI or graphics','no native storage/RP1/USB/network devices','crypto limited primitives only, no full corecrypto or external reseed component','compressor packing startup checks pass; memory-pressure compression not yet tested','Pi3 root-mount regression reaches pmap_remove_pv unexpected PV-head panic, not PID1'],'next':['repair Pi3 physical-page tracking regression and investigate mapping invariants','expand ARM process/VM tests and interactive shell','native SMP for A76 board','native Pi5 interrupt/storage/RP1 support','choose compatible ARM64 userspace and audit Darwin19 vs Apple ARM ABI/dyld requirements']}
(a/'logs/pi5-userspace-acceptance.json').write_text(json.dumps(report,indent=2)+'\n')
p=a/'logs/bootstrap-crypto-build.json';d=json.loads(p.read_text());d['registration']='28 KAT checks and registration passed in real guest, including both accepted PID1 cold boots';p.write_text(json.dumps(d,indent=2)+'\n')
summary='''## ARM64 root and diagnostic PID 1 checkpoint - 2026-10-28

The real Darwin 19.6 ARM64 kernel now mounts a 32 MiB HFS+ RAM-disk root, mounts devfs, and executes our static ARM64 diagnostic init as PID 1 on the partial ravyn-pi5-core model. Two independent 15-second cold runs pass getpid, open, dup2, write, gettimeofday, an unmapped user-pointer EFAULT check, and timed select/heartbeat returns. This is our small assembly test program installed at /sbin/launchd for the kernel init path; it is not Apple launchd, macOS ARM userspace, an interactive shell, or a desktop. Actual Darwin remains one CPU; QEMU exposes four A76 cores, with 8 GiB recognized.

Built the real pthread sources and registered their actual function table in the normal KEC startup phase. Fixed private-global symbol collisions and used the real priority-header helpers. Built a limited LibTomCrypt v1.18.2 provider: real AES ECB/CBC 128/192/256, MD5/SHA1/SHA256/SHA384/SHA512, existing XNU HMAC and seeded early RNG. All 28 independently generated known-answer checks pass in the guest before registration. Unsupported algorithms remain NULL; the source tree's dummy crypto handlers were not registered. Apple corecrypto reference checkout is not used in the build.

Built the real HFS driver and registered its IOResources/IOBSD personality. The C++ part uses the actual embedded-kernel vtable ABI, rather than the desktop SDK layout. Static HFS does not retain an unloadable KEXT load tag; regular builds keep their original behavior. The loader reserves and describes the RAM disk in the Apple device tree and selects rd=md0. Root mount exposed a compressor pointer-packing base that was above the zone map: BCM now encodes offsets from the zone map base, retaining the existing startup round-trip checks for both ends. Memory-pressure compression is not yet validated.

A76 hardware PAN exposed a copyinstr permission-fault loop: the old A53 board configuration omitted user-access toggles. Runtime feature detection now initializes/restores PAN on CPUs that implement it, clears it only around checked copy operations, and skips PAN registers on A53. The register-form write requires bit 22, not integer 1; initial candidates caught this with the retained assertion. Valid user copies plus an unmapped-pointer EFAULT and repeated syscalls pass in the accepted candidate.

Accepted kernel SHA256 29ebf9bd91fbd01166ce86e4c7955ae431ac77870124e0fa56f37b3d8996ddb2. Inputs arm64/images/pi5-init-checked-03, matching unstripped symbols saved there. Accepted logs pi5-init-checked-03-cold-a/b; report arm64/logs/pi5-userspace-acceptance.json. The earlier pi5-init-04/cold-b also run the simpler diagnostic init. Pi3 control mounts HFS but fails later with pmap_remove_pv unexpected PV head 0x2000000000000000; this is unresolved, not an accepted Pi3 userspace boot. No x64 VMware VM/disk/backing chain changed.

Next: fix the Pi3 mapping regression, expand ARM process/VM tests and shell, bring up native SMP, then platform storage and a compatible real ARM userspace. Full Pi5 peripherals, Apple ARM userspace/GUI and physical hardware remain separate future gates. X64 remaining work stays in X64-REMAINING.md. Overall goal incomplete.
'''
for p in [r/'NOTES.md',r/'PLAN.md']:
 with p.open('a') as f:f.write('\n\n'+summary)
(a/'ARM-RUNTIME.md').write_text('# ARM64 runtime checkpoint\n\n'+summary+'''
Reproduce the accepted runtime with existing immutable inputs:

```sh
python3 /mnt/build/ravynOS/arm64/tools/run-pi3-probe.py --name YOUR_UNIQUE_NAME --image-dir /mnt/build/ravynOS/arm64/images/pi5-init-checked-03 --handoff handoff.img --boot-args boot-args.bin --seconds 15
```

For a new root, build host hfsprogs and libdmg-hfsplus first, then run `build-init-root.py --name UNIQUE`. Use `prepare-pi3-kernel.py --board pi5-core --name UNIQUE --ramdisk /absolute/path/to/root.hfs`. The helper refuses to overwrite existing inputs. Kernel build order after SDK headers: build-firehose.py, build-cxa-runtime.py, build-profile-runtime.py, build-pthread-runtime.py, build-bootstrap-crypto.py, build-hfs-runtime.py, build-kernel.py build. Existing source patches must already be applied; mutation scripts in tools record investigation history and are not an idempotent install sequence. `all` ancillary symbol-set generation is still not accepted; `build` links the actual tested kernel.

Host filesystem tools: hfsprogs repository with its Debian patch series and the obsolete Linux sys/sysctl.h include removed, plus libdmg-hfsplus hfsplus target built by CMake. Their versions and source diffs are in the acceptance JSON and docs. Crypto KATs use Python hashlib/hmac and OpenSSL expected outputs, not the backend under test. This checkpoint contains no Apple ARM userspace payload.
''')
for name in ['README.md','PI5-CORE.md']:
 p=a/name;s=p.read_text();p.write_text('> Current checkpoint: HFS+ root and own static ARM64 PID 1 pass on Pi5-core. See ARM-RUNTIME.md and logs/pi5-userspace-acceptance.json. Earlier pthread-blocker sections below are historical. Pi3 userspace regression remains open.\n\n'+s)
# Mirror only project docs/tools and bounded evidence, not source trees or live VMs.
for name in ['NOTES.md','PLAN.md']:shutil.copy2(r/name,w/name)
for folder in ['tools','docs','logs']:
 dest=w/'arm64'/folder;dest.mkdir(parents=True,exist_ok=True)
 for src in (a/folder).iterdir():
  if src.is_file() and src.suffix!='.sock' and src.stat().st_size<20*1024*1024:shutil.copy2(src,dest/src.name)
for name in ['README.md','PI5-CORE.md','ARM-RUNTIME.md']:shutil.copy2(a/name,w/'arm64'/name)
dest=w/'arm64/images/pi5-init-checked-03';dest.mkdir(parents=True,exist_ok=True)
for src in profile.iterdir():
 if src.is_file():shutil.copy2(src,dest/src.name);assert sha(src)==sha(dest/src.name)
print(json.dumps({'status':'saved and mirrored','kernel':m['kernel_sha256'],'runs':runs},indent=2))