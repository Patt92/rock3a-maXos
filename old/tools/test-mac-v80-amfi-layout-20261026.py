from pathlib import Path
import json,hashlib,subprocess,struct
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/mac-v80-amfi-layout-tests";w.mkdir(exist_ok=True)
audit=json.loads((r/"logs/monterey-sandbox-mac-slot-diff.json").read_text());layout=audit["layouts"];info=json.loads((r/"logs/monterey-mac-v80-source.json").read_text());supported=set(info["compatible"])
changed={q["name"]:q for q in layout["R"] if q["slot"] in [38,62,63,82,83,84,97,98,99,113,118,157,189,198,200,201,212,259,261,304,312]}
stub=w/"include/security";stub.mkdir(parents=True,exist_ok=True)
types=sorted({q["type"] for q in layout["C"]})
s=["#include <sys/types.h>","#include <stdint.h>","#include <stddef.h>","typedef int mac_policy_handle_t;","struct mac_policy_conf;"]
s += ["typedef int cpu_type_t; typedef void *kauth_cred_t; typedef void *socket_t; typedef uint64_t user_addr_t; struct fileglob; struct mount; struct label; struct vnode; struct attrlist; struct proc; struct componentname; struct thread; typedef void *io_object_t;"]
s += ["typedef int "+name+"(void);" for name in types]
s += ["struct mac_policy_ops {"]+["    "+q["type"]+" *"+q["name"]+";" for q in layout["C"]]+["};"]
(stub/"mac_policy.h").write_text("\n".join(s)+"\n")
code=r'''
#define _DEFAULT_SOURCE 1
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <security/mac_policy_v80.h>
static int marker(void){return 7;}
int main(void){
 struct mac_policy_ops_v80 modern={0};
 struct mac_policy_ops legacy;
 unsigned char before[sizeof(legacy)],expected[sizeof(legacy)];
 unsigned long checks=0;
 int (*fn)(void)=marker;uintptr_t address=0;memcpy(&address,&fn,sizeof(address));
 assert(mac_policy_translate_v80(0,&legacy)==EINVAL);checks++;
 assert(mac_policy_translate_v80(&modern,0)==EINVAL);checks++;
'''
byname={q["name"]:q for q in layout["C"]}
for q in layout["R"]:
 if q["name"] in supported:
  offset=byname[q["name"]]["slot"]*8
  code+='\n memset(&modern,0,sizeof(modern));memset(&legacy,0xa5,sizeof(legacy));\n'
  code+=f' modern.{q["name"]}=marker;\n'
  code+=f' memset(expected,0,sizeof(expected));memcpy(expected+{offset},&address,sizeof(address));\n'
  code+=' assert(mac_policy_translate_v80(&modern,&legacy)==0);assert(memcmp(&legacy,expected,sizeof(legacy))==0);checks++;\n'
 elif q["name"] in changed:
  code+='\n memset(&modern,0,sizeof(modern));memset(&legacy,0xa5,sizeof(legacy));\n'
  code+=f' memcpy(&modern.{q["name"]},&address,sizeof(address));\n'
  code+=' memset(expected,0,sizeof(expected));assert(mac_policy_translate_v80(&modern,&legacy)==0);assert(memcmp(&legacy,expected,sizeof(legacy))==0);checks++;\n'
 else:
  code+='\n memset(&modern,0,sizeof(modern));memset(&legacy,0xa5,sizeof(legacy));memcpy(before,&legacy,sizeof(legacy));\n'
  code+=f' modern.unsupported_slot_{q["slot"]}=address;\n'
  code+=' assert(mac_policy_translate_v80(&modern,&legacy)==ENOTSUP);assert(memcmp(&legacy,before,sizeof(legacy))==0);checks++;\n'
ops=json.loads((r/"logs/monterey-sandbox-binary-ops.json").read_text())
data=(r/"build/monterey-sandbox-analysis/Sandbox-monterey").read_bytes()
offset=ops["file_offset"];offset=int(offset,0) if isinstance(offset,str) else offset
values=struct.unpack_from("<335Q",data,offset)
code+='\n static const uint64_t cells[335]={'+",".join(str(v)+"ULL" for v in values)+'};\n'
code+=' memcpy(&modern,cells,sizeof(modern));memset(expected,0,sizeof(expected));\n'
for q in layout["R"]:
 if q["name"] in supported and values[q["slot"]]:
  code+=f' memcpy(expected+{byname[q["name"]]["slot"]*8},&cells[{q["slot"]}],8);\n'
code+=' assert(mac_policy_translate_v80(&modern,&legacy)==0);assert(memcmp(&legacy,expected,sizeof(legacy))==0);checks++;\n printf("MAC_V80_LAYOUT_RESULT checks=%lu failures=0\\n",checks);return 0;}\n'
source=w/"test.c";source.write_text(code)
cmd=["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-fsanitize=undefined","-I"+str(w/"include"),"-I"+str(x),str(source),"-o",str(w/"test")]
p=subprocess.run(cmd,capture_output=True,text=True);assert p.returncode==0,p.stderr
p=subprocess.run([str(w/"test")],capture_output=True,text=True)
j={"command":cmd,"exit_code":p.returncode,"stdout":p.stdout,"stderr":p.stderr,"source_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),"typed_mappings":len(supported),"typed_changed_slots":9,"typed_new_slots":12,"reject_slots":335-len(supported)-len(changed),"exact_donor_table_translates":True,"actual_driver_loaded":False,"scope":"actual generated translator/header compiled with synthetic callback typedefs for host layout tests; kernel build independently checks real callback types; not native lifetime/race coverage"}
(r/"logs/monterey-mac-v80-amfi-layout-tests.json").write_text(json.dumps(j,indent=2)+"\n");print(json.dumps(j,indent=2));raise SystemExit(p.returncode)
