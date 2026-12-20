from pathlib import Path
import shutil,json,hashlib,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';win=Path('/mnt/c/Users/Whoever/Documents/ravynOS');w=win/'arm64'
intro='''## Latest checkpoint: Pi 5 core model, platform attached

The earlier missing-platform panic is resolved. A custom QEMU Cortex-A76/GICv2/PL011 development model now boots the real kernel with 8 GiB and 16 KiB software pages. Normal IOKit platform attachment, device-tree nub publication and real timer IRQ dispatch pass on two cold runs. Four cores exist; Darwin is explicitly limited to one active core. The current stop is the missing real pthread kernel extension during BSD initialization. No root filesystem, shell or macOS ARM apps yet. RP1, native BCM2712 storage, graphics and board firmware are not emulated.

See [PI5-CORE.md](PI5-CORE.md) and logs/pi5-platform-acceptance.json for exact evidence, model fidelity, hashes and reproduction. The Pi 3 control still reaches attachment and the same later dependency panic.

'''
p=a/'README.md';s=p.read_text().replace('## Actual checkpoint','## Earlier first-kernel checkpoint (superseded)').replace('The current honest stop is:','The earlier stop was:');s=s.replace('## Earlier first-kernel checkpoint (superseded)',intro+'## Earlier first-kernel checkpoint (superseded)',1);p.write_text(s)
entry='''

## ARM64 Pi 5 core model — 2026-10-28

User asked to get the platform attached and emulate the Pi 5 as closely as possible. Implemented RavynBCMPlatform using real IODTPlatformExpert matching/enumeration, skipping only an actually zero-size optional built-in personality section. Finalized the capped discovered CPU count after platform startup, resolving the commpage wait. Attached on both Pi3 control and custom Pi5-core.

Pinned QEMU11.1.2 source4fc49f46dc95d4a27de2509e7fceb2931e91faeb; local ravyn-pi5-core inherits virtual-platform infrastructure but exposes four Cortex-A76 cores (MPIDR0/100/200/300),8GiB low DDR, GICv2 distributor107fff9000/CPU107fffa000, debug PL011107d001000/SPI121,54MHz architectural counter. RP1/BCM2712 storage/VideoCore7/EEPROM/PMIC/nativePCIeUSBnetwork absent; this is an explicit core development approximation, not full Pi5 emulation or hardware boot. ActualDarwin remainscpus1. OldBCMboard compileconfig reused with runtimeDTI/O selection.

Fixed8GiBbootstraptable exhaustion (8->32hardwarepages), page-vs-byte assertion, and A53-onlylocaltimerrouterwrite. Real PL011polledconsole and GICearlytimerIRQhandler implemented. StandaloneGICcontrolcaught wrongPPIwiringafterexpandinginterruptcount; fixed QEMUindex, then actualDarwinrecorded247and246timerIRQsoncoldb/c. Kernelindependentlyreports8GiB and16KiBsoftwarepages. NoIRQdeliverybypass. Scopedsource/QEMUdiffchecks pass; Pi3latestkernelregressionattachesandreachessamepthreadgate.

CurrentkernelSHA542ee8937d097ba0f631895820303eb1f28111b13dd0db9a7473b3aac224892d; QEMUbinarySHA2844d5943c32910de7c2b3bf1778819c4fce4f8e65f3605e6a33bda96f4b5a79. FullPI5-CORE.md and logs/pi5-platform-acceptance.json. Inputs images/pi5-core-03. Acceptedprobespi5-core-03-cold-b/c; fullrawserial,CPUQOM,physicalkernelstate,exceptiontraceandmemorytreepreserved. Earliercold-a pre-QEMUPPIwiringfixhaszeroIRQcountandisnotinterruptacceptance. Failedfirst03QMPconnectionracepreserved; subsequentrunnerretriesreadiness. One1.5GiBrepeatedexceptiondebugtracewastrimmedtofirst64KiB; firstboundedfailuretraceintact. DiagnosticgdbhelpersnowdisableverboseQEMUexceptiontraces.

Next: build/register realARMpthreadkernelcomponent (kern_init.c/kern_support.c/kern_synch.c and pthread_start/pthread_kext_register) through properstartup, notsuppresspanic; thenrootstorage/PID1 andnativeSMP. CurrentrealBSDpanic: pthread kernel extension not loaded(functiontableNULL). Platformattachment/coremodelmilestoneONLY, noOSboot/shell/macOSARMappacceptance. X64acceptedVMs/artifactspreserved; remainingX64fileunchanged.
'''
for base in [r,win]:
 for name in ['NOTES.md','PLAN.md']:
  with (base/name).open('a') as f:f.write(entry)
# Preserve debugger symbols belonging to this precise kernel checkpoint.
shutil.copy2(a/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837.unstripped',a/'images/pi5-core-03/kernel.arm64.unstripped')
for sub in ['tools','docs']:
 dst=w/sub;dst.mkdir(parents=True,exist_ok=True)
 for p in (a/sub).iterdir():
  if p.is_file():shutil.copy2(p,dst/p.name)
(w/'logs').mkdir(parents=True,exist_ok=True)
for p in (a/'logs').iterdir():
 if p.is_file() and not p.is_socket() and p.stat().st_size<10*1024**2:shutil.copy2(p,w/'logs'/p.name)
for profile in ['pi5-core-03','platform-pi3-regression-01']:
 shutil.copytree(a/'images'/profile,w/'images'/profile,dirs_exist_ok=True)
for name in ['README.md','PI5-CORE.md']:shutil.copy2(a/name,w/name)
(w/'build/qemu-pi5-core').mkdir(parents=True,exist_ok=True)
shutil.copy2(a/'build/qemu-pi5-core/qemu-system-aarch64',w/'build/qemu-pi5-core/qemu-system-aarch64')
for name in ['pi5-gic-control.elf','pi5-uart-control.elf']:shutil.copy2(a/'build'/name,w/'build'/name)
for rel in ['logs/pi5-platform-acceptance.json','PI5-CORE.md','images/pi5-core-03/kernel.arm64.macho','build/qemu-pi5-core/qemu-system-aarch64']:
 assert hashlib.sha256((a/rel).read_bytes()).digest()==hashlib.sha256((w/rel).read_bytes()).digest()
assert (r/'X64-REMAINING.md').read_bytes()==(win/'X64-REMAINING.md').read_bytes()
print('Saved and hash-verified Windows/Linux checkpoint; accepted x64 backlog copies unchanged.')