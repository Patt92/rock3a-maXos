from pathlib import Path
import shutil,subprocess,json,hashlib
r=Path('/mnt/build/ravynOS');a=r/'arm64';x=r/'src/ravynos/Kernel/xnu';kernel=a/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837';profile=a/'images/arm-bigsur-child-08';m=json.loads((profile/'inputs.json').read_text());assert hashlib.sha256(kernel.read_bytes()).hexdigest()==m['kernel_sha256'];shutil.copy2(Path(str(kernel)+'.unstripped'),profile/'kernel.arm64.unstripped');shutil.copy2(a/'logs/kernel-build.log',a/'logs/kernel-build-before-native16k.log')
p=x/'osfmk/arm/proc_reg.h';b=a/'build/source-before/proc-reg-before-bcm-native16k.h';shutil.copy2(p,b);s=p.read_text();needle='''#define __ARM_DEBUG__             7
#define __ARM64_PMAP_SUBPAGE_L1__ 1
#else''';assert s.count(needle)==1;s=s.replace(needle,'''#define __ARM_DEBUG__             7
/* macOS arm64e assumes 47-bit pointers when stripping signed metadata.
 * Native 16 KiB, three-level tables cover 47 bits without a subpage root. */
#define __ARM_16K_PG__            1
#else''');p.write_text(s);(a/'docs/arm-native16k-47bit-pmap.patch').write_text(subprocess.run(['diff','-u',str(b),str(p)],capture_output=True,text=True).stdout)