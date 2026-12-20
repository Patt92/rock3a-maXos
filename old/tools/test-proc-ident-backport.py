from pathlib import Path
import hashlib,json,re,subprocess,os
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
w=r/"build/monterey-proc-ident-tests";w.mkdir(exist_ok=True)
text=(x/"bsd/kern/kern_proc.c").read_text();reference=(ref/"bsd/kern/kern_proc.c").read_text()
def function(s,name,kind):
 start=s.index(kind+"\n"+name+"(");brace=s.index("{",start);depth=1;pos=brace+1
 while depth:depth+=(s[pos]=="{")-(s[pos]=="}");pos+=1
 return s[start:pos]
parts=[]
for name,kind in [("proc_ident","struct proc_ident"),("proc_find_ident","proc_t"),("proc_isinitproc","int"),("proc_is_translated","boolean_t")]:
 f=function(text,name,kind);assert f==function(reference,name,kind),name;parts.append(f)
header=(x/"bsd/sys/proc_internal.h").read_text();decl=re.search(r"struct proc_ident \{.*?\n\};",header,re.S).group()
h=r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
typedef int pid_t;
typedef int boolean_t;
#define __unused __attribute__((unused))
struct proc {uint64_t uniqueid;int pid,version,refs;};
typedef struct proc *proc_t;
#define PROC_NULL ((proc_t)0)
static proc_t live,initproc;
static int finds,releases,checks;
static proc_t proc_find(int pid){finds++;if(live&&live->pid==pid){live->refs++;return live;}return 0;}
static int proc_rele(proc_t p){assert(p&&p->refs>0);p->refs--;releases++;return 0;}
static int proc_pid(proc_t p){return p->pid;}
static uint64_t proc_uniqueid(proc_t p){return p->uniqueid;}
static int proc_pidversion(proc_t p){return p->version;}
'''
tests=r'''
_Static_assert(sizeof(struct proc_ident)==16,"identity size");
_Static_assert(offsetof(struct proc_ident,p_uniqueid)==0,"identity uniqueid offset");
_Static_assert(offsetof(struct proc_ident,p_pid)==8,"identity pid offset");
_Static_assert(offsetof(struct proc_ident,p_idversion)==12,"identity version offset");
#define CHECK(name,condition) do {assert(condition);checks++;printf("PROC_IDENT_CHECK %s PASS\n",name);}while(0)
int main(void){
 struct proc first={UINT64_C(0x123456780000abcd),42,7,1},reused={UINT64_C(0x123456780000abce),42,8,1},impostor={1,1,1,1};
 live=&first;struct proc_ident id=proc_ident(&first);
 CHECK("snapshot_all_fields",id.p_uniqueid==first.uniqueid&&id.p_pid==42&&id.p_idversion==7);
 CHECK("snapshot_does_not_take_reference",first.refs==1&&finds==0);
 proc_t p=proc_find_ident(&id);
 CHECK("lookup_returns_referenced_match",p==&first&&first.refs==2);
 proc_rele(p);CHECK("caller_can_release_success",first.refs==1&&releases==1);
 struct proc_ident wrong=id;wrong.p_uniqueid++;
 CHECK("wrong_uniqueid_denied_and_released",proc_find_ident(&wrong)==PROC_NULL&&first.refs==1&&releases==2);
 wrong=id;wrong.p_idversion++;
 CHECK("wrong_version_denied_and_released",proc_find_ident(&wrong)==PROC_NULL&&first.refs==1&&releases==3);
 wrong=id;wrong.p_pid++;
 CHECK("absent_pid_returns_null_without_release",proc_find_ident(&wrong)==PROC_NULL&&first.refs==1&&releases==3);
 live=&reused;
 CHECK("reused_pid_rejects_old_identity",proc_find_ident(&id)==PROC_NULL&&reused.refs==1&&releases==4);
 id=proc_ident(&reused);p=proc_find_ident(&id);
 CHECK("reused_pid_accepts_new_identity",p==&reused&&reused.refs==2);proc_rele(p);
 live=0;CHECK("exited_process_returns_null",proc_find_ident(&id)==PROC_NULL&&reused.refs==1);
 CHECK("init_not_created",proc_isinitproc(0)==0&&proc_isinitproc(&impostor)==0);
 initproc=&first;CHECK("init_is_pointer_identity",proc_isinitproc(&first)==1&&proc_isinitproc(&impostor)==0&&proc_isinitproc(0)==0);
 CHECK("reference_no_translation",proc_is_translated(&first)==0&&proc_is_translated(0)==0);
 CHECK("reference_balance",first.refs==1&&reused.refs==1&&impostor.refs==1&&finds==7&&releases==5);
 printf("PROC_IDENT_RESULT checks=%d failures=0\n",checks);
 return 0;
}
'''
c=w/"extracted-proc-ident.c";c.write_text(h+"\n"+decl+"\n"+"\n\n".join(parts)+tests)
cmd=["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-fsanitize=undefined",str(c),"-o",str(w/"test")]
p=subprocess.run(cmd,text=True,capture_output=True);assert p.returncode==0,p.stderr
env=os.environ.copy();removed_preload=bool(env.pop("LD_PRELOAD",None))
p=subprocess.run([str(w/"test")],text=True,capture_output=True,env=env)
j={"command":cmd,"exit_code":p.returncode,"stdout":p.stdout,"stderr":p.stderr,"extracted_source_sha256":hashlib.sha256(c.read_bytes()).hexdigest(),"reference_functions_byte_equal":True,"test_child_preload_removed":removed_preload,"sanitizer":"UBSan; ASan runtime order incompatible and static runtime absent","scope":"Host execution of exact extracted kernel function bodies against controlled process/reference models; not a native kernel race or real proc_find lifetime test"}
(r/"logs/monterey-proc-ident-host-tests.json").write_text(json.dumps(j,indent=2)+"\n")
print(json.dumps(j,indent=2));raise SystemExit(p.returncode)
