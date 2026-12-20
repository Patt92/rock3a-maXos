from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");src=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
backup=r/"build/mac-v80-probe-signals-baseline";backup.mkdir()
shutil.copy2(src,backup/src.name);shutil.copy2(r/"tools/mac-v80-probe.c",backup/"mac-v80-probe.c");shutil.copy2(r/"build/mac-v80-probe/mac-v80-probe",backup/"mac-v80-probe");shutil.copy2(r/"logs/mac-v80-probe-build.json",backup/"build.json")
s=src.read_text().replace('#include <sys/signal.h>','#include <sys/signal.h>\n#include <sys/attr.h>')
insert=r'''
static int legacy_getattr(kauth_cred_t,struct vnode *,struct label *,struct attrlist *attrs) {
    if(!target(current_proc()))return 0;
    int error=(attrs->commonattr & ATTR_CMN_FILEID)?EPERM:0;
    IOLog("RAVYN-MACV80_GETATTR abi=62 attrs=%x error=%d\n",attrs->commonattr,error);
    return error;
}
static int modern_getattr(kauth_cred_t,struct vnode *,struct label *,struct attrlist *attrs,uint64_t options) {
    if(!target(current_proc()))return 0;
    int error=(options & FSOPT_NOFOLLOW)?EACCES:0;
    IOLog("RAVYN-MACV80_GETATTR abi=80 attrs=%x options=%llx error=%d\n",attrs->commonattr,(unsigned long long)options,error);
    return error;
}
'''
s=s.replace("bool RavynMacPolicyProbe::start(",insert+"\nbool RavynMacPolicyProbe::start(")
s=s.replace("old_ops.mpo_proc_check_signal=legacy_signal;","old_ops.mpo_proc_check_signal=legacy_signal;\n    old_ops.mpo_vnode_check_getattrlist=legacy_getattr;")
s=s.replace("new_ops.mpo_proc_check_signal=modern_signal;","new_ops.mpo_proc_check_signal=modern_signal;\n    new_ops.mpo_vnode_check_getattrlist=modern_getattr;")
src.write_text(s)
p=r/"tools/mac-v80-probe.c";s=p.read_text().replace("#include <errno.h>","#include <errno.h>\n#include <sys/attr.h>\n#include <string.h>")
insert=r'''
 struct attrlist attrs;unsigned char result[256];
 memset(&attrs,0,sizeof(attrs));attrs.bitmapcount=ATTR_BIT_MAP_COUNT;attrs.commonattr=ATTR_CMN_OBJTYPE;
 errno=0;rc=getattrlist("/bin/echo",&attrs,result,sizeof(result),FSOPT_NOFOLLOW);error=errno;
 pass=rc==-1&&error==EACCES;checks++;failures+=!pass;
 printf("MACV80_TEST getattr_modern_deny rc=%d errno=%d pass=%d\n",rc,error,pass);
 attrs.commonattr=ATTR_CMN_FILEID;
 errno=0;rc=getattrlist("/bin/echo",&attrs,result,sizeof(result),0);error=errno;
 pass=rc==-1&&error==EPERM;checks++;failures+=!pass;
 printf("MACV80_TEST getattr_legacy_deny rc=%d errno=%d pass=%d\n",rc,error,pass);
 attrs.commonattr=ATTR_CMN_OBJTYPE;
 errno=0;rc=getattrlist("/bin/echo",&attrs,result,sizeof(result),0);error=errno;
 pass=rc==0;checks++;failures+=!pass;
 printf("MACV80_TEST getattr_allow rc=%d errno=%d pass=%d\n",rc,error,pass);
'''
s=s.replace(' printf("MACV80_RESULT',insert+'\n printf("MACV80_RESULT');p.write_text(s)
# Separate kernel snapshot; retain accepted v2 kernel.
p=r/"tools/snapshot-mac-v80-kernel.py"
s=p.read_text().replace("kernel-monterey-mac-v80","kernel-monterey-mac-v80-signatures").replace("source-kernel-symbols-before-mac-v80.txt","source-kernel-symbols-before-mac-v80-signatures.txt")
(r/"tools/snapshot-mac-v80-signatures-kernel.py").write_text(s)
