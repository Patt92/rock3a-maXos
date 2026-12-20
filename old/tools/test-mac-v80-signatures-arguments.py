from pathlib import Path
import re,json,subprocess,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/mac-v80-signatures-argument-tests";w.mkdir(exist_ok=True)
stub=w/"include/security";stub.mkdir(parents=True,exist_ok=True)
base=(r/"build/mac-v80-signatures-layout-tests/include/security/mac_policy.h").read_text()
names=["file_check_set","mount_check_fsctl","system_check_sysctlbyname","proc_check_debug","socket_check_ioctl","vnode_check_getattrlist","vnode_check_ioctl","vnode_check_searchfs"]
def typedef(text,name):
 m=re.search(r"typedef\s+[^;{}]*?\b"+name+r"\s*\([^;{}]*?\)\s*;",text,re.S);assert m,name
 return m[0]
for n in names:base=base.replace("typedef int mpo_"+n+"_t(void);",typedef((x/"security/mac_policy.h").read_text(),"mpo_"+n+"_t"))
(stub/"mac_policy.h").write_text("typedef unsigned int u_int; struct proc;\n"+base)
internal=(x/"security/mac_internal.h").read_text()
start=internal.index("#define MAC_CHECK_ABI_ONE");end=internal.index("#define MAC_CHECK(check,",start)
macros=internal[start:end]
src=(x/"security/mac_base.c").read_text();start=src.index("int\nmac_error_select(");end=src.index("\n}\n",start)+3;errorfn=src[start:end]
code=r'''
#define _DEFAULT_SOURCE 1
#include <assert.h>
#include <stdio.h>
#include <strings.h>
#include <security/mac_policy_v80.h>
typedef unsigned int u_int;
struct proc {int marker;};
struct proc_ident {uint64_t uniqueid;int pid,idversion;};
struct attrlist {int marker;};
struct mac_policy_conf {const struct mac_policy_ops *mpc_ops;int mpc_runtime_flags;};
struct entry {struct mac_policy_conf *mpc;};
static struct {unsigned int staticmax,maxindex;struct entry entries[4];} mac_policy_list;
static int busy,unbusy;
static int mac_policy_list_conditional_busy(void){busy++;return 1;}
static void mac_policy_list_unbusy(void){unbusy++;}
''' + errorfn + macros+r'''
static struct mac_policy_ops old;
static struct mac_policy_ops_v80 modern;
static struct mac_policy_conf op={&old,0},np={(const struct mac_policy_ops *)&modern,MPC_RUNTIME_FLAG_RAVYN_OPS_V80};
static int oc,nc,od,nd,checks;
static size_t length;static unsigned long command;static uint64_t options_seen;
static struct proc process;static struct proc_ident identity={0x123456789abcdef0ULL,123,456};
static struct attrlist search={1},returns={2};
static int ofile(kauth_cred_t c,struct fileglob*f,char*b,int len){(void)c;(void)f;(void)b;oc++;assert(len==123);return od;}
static int nfile(kauth_cred_t c,struct fileglob*f,char*b,size_t len){(void)c;(void)f;(void)b;nc++;length=len;return nd;}
static int omount(kauth_cred_t c,struct mount*m,struct label*l,unsigned int cmd){(void)c;(void)m;(void)l;oc++;command=cmd;return od;}
static int nmount(kauth_cred_t c,struct mount*m,struct label*l,unsigned long cmd){(void)c;(void)m;(void)l;nc++;command=cmd;return nd;}
static int osys(kauth_cred_t c,const char*s,int*n,u_int len,user_addr_t a,size_t b,user_addr_t d,size_t e){(void)c;(void)s;(void)n;(void)a;(void)b;(void)d;(void)e;oc++;assert(len==123);return od;}
static int nsys(kauth_cred_t c,const char*s,int*n,size_t len,user_addr_t a,size_t b,user_addr_t d,size_t e){(void)c;(void)s;(void)n;(void)a;(void)b;(void)d;(void)e;nc++;length=len;return nd;}
static int odebug(kauth_cred_t c,struct proc*p){(void)c;oc++;assert(p==&process);return od;}
static int ndebug(kauth_cred_t c,struct proc_ident*p){(void)c;nc++;assert(p==&identity&&p->uniqueid==0x123456789abcdef0ULL&&p->pid==123&&p->idversion==456);return nd;}
static int osocket(kauth_cred_t c,socket_t s,unsigned int cmd,struct label*l){(void)c;(void)s;(void)l;oc++;command=cmd;return od;}
static int nsocket(kauth_cred_t c,socket_t s,unsigned long cmd,struct label*l){(void)c;(void)s;(void)l;nc++;command=cmd;return nd;}
static int oattr(kauth_cred_t c,struct vnode*v,struct label*l,struct attrlist*a){(void)c;(void)v;(void)l;oc++;assert(a==&search);return od;}
static int nattr(kauth_cred_t c,struct vnode*v,struct label*l,struct attrlist*a,uint64_t opts){(void)c;(void)v;(void)l;nc++;assert(a==&search);options_seen=opts;return nd;}
static int oioctl(kauth_cred_t c,struct vnode*v,struct label*l,unsigned int cmd){(void)c;(void)v;(void)l;oc++;command=cmd;return od;}
static int nioctl(kauth_cred_t c,struct vnode*v,struct label*l,unsigned long cmd){(void)c;(void)v;(void)l;nc++;command=cmd;return nd;}
static int osearch(kauth_cred_t c,struct vnode*v,struct label*l,struct attrlist*a){(void)c;(void)v;(void)l;oc++;assert(a==&search);return od;}
static int nsearch(kauth_cred_t c,struct vnode*v,struct label*l,struct attrlist*a,struct attrlist*b){(void)c;(void)v;(void)l;nc++;assert(a==&returns&&b==&search);return nd;}
static void reset(int mode){
 oc=nc=od=nd=busy=unbusy=0;length=0;command=0;options_seen=0;
 memset(&mac_policy_list,0,sizeof(mac_policy_list));
 if(mode==0){mac_policy_list.staticmax=2;mac_policy_list.maxindex=1;mac_policy_list.entries[0].mpc=&op;mac_policy_list.entries[1].mpc=&np;}
 if(mode==1){mac_policy_list.staticmax=0;mac_policy_list.maxindex=3;mac_policy_list.entries[1].mpc=&op;mac_policy_list.entries[3].mpc=&np;}
 if(mode==2){mac_policy_list.staticmax=1;mac_policy_list.maxindex=3;mac_policy_list.entries[0].mpc=&np;mac_policy_list.entries[3].mpc=&op;}
}
#define EXPECT_BOTH() do {assert(error==0&&oc==1&&nc==1&&busy==1&&unbusy==1);checks++;}while(0)
int main(void){
 old.mpo_file_check_set=ofile;modern.mpo_file_check_set=nfile;
 old.mpo_mount_check_fsctl=omount;modern.mpo_mount_check_fsctl=nmount;
 old.mpo_system_check_sysctlbyname=osys;modern.mpo_system_check_sysctlbyname=nsys;
 old.mpo_proc_check_debug=odebug;modern.mpo_proc_check_debug=ndebug;
 old.mpo_socket_check_ioctl=osocket;modern.mpo_socket_check_ioctl=nsocket;
 old.mpo_vnode_check_getattrlist=oattr;modern.mpo_vnode_check_getattrlist=nattr;
 old.mpo_vnode_check_ioctl=oioctl;modern.mpo_vnode_check_ioctl=nioctl;
 old.mpo_vnode_check_searchfs=osearch;modern.mpo_vnode_check_searchfs=nsearch;
 int error;unsigned long wide=0x12345678abcdef01UL;
 for(int mode=0;mode<3;mode++){
 reset(mode);MAC_CHECK_ABI(file_check_set,(0,0,0,123),(0,0,0,(size_t)123),1,1);EXPECT_BOTH();assert(length==123);
 reset(mode);MAC_CHECK_ABI(mount_check_fsctl,(0,0,0,123),(0,0,0,123UL),1,1);EXPECT_BOTH();
 reset(mode);MAC_CHECK_ABI(system_check_sysctlbyname,(0,0,0,123,0,0,0,0),(0,0,0,(size_t)123,0,0,0,0),1,1);EXPECT_BOTH();assert(length==123);
 reset(mode);MAC_CHECK_ABI(proc_check_debug,(0,&process),(0,&identity),1,1);EXPECT_BOTH();
 reset(mode);MAC_CHECK_ABI(socket_check_ioctl,(0,0,123,0),(0,0,123UL,0),1,1);EXPECT_BOTH();
 reset(mode);MAC_CHECK_ABI(vnode_check_getattrlist,(0,0,0,&search),(0,0,0,&search,UINT64_C(0xfedcba9876543210)),1,1);EXPECT_BOTH();assert(options_seen==UINT64_C(0xfedcba9876543210));
 reset(mode);MAC_CHECK_ABI(vnode_check_ioctl,(0,0,0,123),(0,0,0,123UL),1,1);EXPECT_BOTH();
 reset(mode);MAC_CHECK_ABI(vnode_check_searchfs,(0,0,0,&search),(0,0,0,&returns,&search),1,1);EXPECT_BOTH();
 reset(mode);MAC_CHECK_ABI(mount_check_fsctl,(0,0,0,(u_int)wide),(0,0,0,wide),wide<=(u_int)-1,1);assert(error==EINVAL&&oc==0&&nc==1&&command==wide);checks++;
 reset(mode);MAC_CHECK_ABI(socket_check_ioctl,(0,0,(u_int)wide,0),(0,0,wide,0),wide<=(u_int)-1,1);assert(error==EINVAL&&oc==0&&nc==1&&command==wide);checks++;
 reset(mode);MAC_CHECK_ABI(vnode_check_ioctl,(0,0,0,(u_int)wide),(0,0,0,wide),wide<=(u_int)-1,1);assert(error==EINVAL&&oc==0&&nc==1&&command==wide);checks++;
 reset(mode);MAC_CHECK_ABI(vnode_check_searchfs,(0,0,0,&search),(0,0,0,0,&search),1,0);assert(error==EINVAL&&oc==1&&nc==0);checks++;
 reset(mode);od=EPERM;nd=EACCES;MAC_CHECK_ABI(proc_check_debug,(0,&process),(0,&identity),1,1);assert(error==EACCES&&oc==1&&nc==1);checks++;
 }
 printf("MAC_V80_ARGUMENT_RESULT checks=%d failures=0\n",checks);return 0;
}
'''
p=w/"test.c";p.write_text(code)
cmd=["cc","-std=c11","-Wall","-Wextra","-Werror","-O2","-fsanitize=undefined","-I"+str(w/"include"),"-I"+str(x),str(p),"-o",str(w/"test")]
c=subprocess.run(cmd,capture_output=True,text=True);assert c.returncode==0,c.stderr
t=subprocess.run([str(w/"test")],capture_output=True,text=True)
report={"command":cmd,"exit_code":t.returncode,"stdout":t.stdout,"stderr":t.stderr,"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"scope":"actual extracted dispatch macros and error selection; exact eight old/new typedefs; modeled policy list and busy calls, not native concurrency"}
(r/"logs/monterey-mac-v80-signatures-argument-tests.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report,indent=2));assert t.returncode==0
