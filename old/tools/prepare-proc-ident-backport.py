from pathlib import Path
import hashlib,json,shutil,subprocess
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
files=["bsd/kern/kern_proc.c","bsd/sys/proc.h","bsd/sys/proc_internal.h"]
backup=r/"build/monterey-proc-ident-before";backup.mkdir(exist_ok=False)
before={}
for name in files:
 p=x/name;b=backup/name;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,b);before[name]=hashlib.sha256(p.read_bytes()).hexdigest()
def function(text,name,return_type):
 start=text.index(return_type+"\n"+name+"(");brace=text.index("{",start);depth=1;pos=brace+1
 while depth:
  depth+=(text[pos]=="{")-(text[pos]=="}");pos+=1
 return text[start:pos]
source=(ref/"bsd/kern/kern_proc.c").read_text()
helpers="\n\n".join(function(source,name,kind) for name,kind in [("proc_ident","struct proc_ident"),("proc_find_ident","proc_t")])
p=x/files[0];t=p.read_text();needle="proc_t\nproc_find(int pid)\n"
assert needle in t and "proc_find_ident(" not in t
t=t.replace(needle,"/* Monterey process identities: callers snapshot current/referenced processes. */\n"+helpers+"\n\n"+needle,1)
needle="int\nproc_pidversion(proc_t p)\n";assert needle in t
t=t.replace(needle,function(source,"proc_isinitproc","int")+"\n\n"+needle,1)
needle="int\nproc_is_classic(proc_t p __unused)\n";assert needle in t
t=t.replace(needle,function(source,"proc_is_translated","boolean_t")+"\n\n"+needle,1);p.write_text(t)
p=x/files[1];t=p.read_text();needle="extern proc_t proc_find(int pid);";assert needle in t
t=t.replace(needle,needle+"\nstruct proc_ident;\n/* Returns a referenced live process only if all identity fields still match. */\nextern proc_t proc_find_ident(struct proc_ident const *ident);",1)
needle="extern int proc_pidversion(proc_t);";assert needle in t
t=t.replace(needle,needle+"\nextern int proc_isinitproc(proc_t);\nextern boolean_t proc_is_translated(proc_t);",1);p.write_text(t)
p=x/files[2];t=p.read_text();needle="struct label;\n";assert needle in t
t=t.replace(needle,needle+"""
/* Monterey stable process identity; not embedded into the legacy proc layout. */
struct proc_ident {
    uint64_t p_uniqueid;
    pid_t p_pid;
    int p_idversion;
};

/* Snapshot only the current process or a process with a held reference. */
extern struct proc_ident proc_ident(proc_t p);
""",1);p.write_text(t)
patch=[]
for name in files:
 p=subprocess.run(["diff","-u","--label","a/"+name,"--label","b/"+name,str(backup/name),str(x/name)],text=True,capture_output=True)
 assert p.returncode==1;ptext=p.stdout;patch.append(ptext)
(r/"patches/monterey-proc-ident.patch").write_text("".join(patch))
j={"reference":"src/apple-xnu-8020.140.41-reference/bsd/kern/kern_proc.c","reference_sha256":hashlib.sha256((ref/"bsd/kern/kern_proc.c").read_bytes()).hexdigest(),"source_before":before,"source_after":{name:hashlib.sha256((x/name).read_bytes()).hexdigest() for name in files},"scope":"exact reference proc_ident/proc_find_ident/proc_isinitproc/proc_is_translated; existing proc struct layout and legacy MAC dispatch preserved","runtime":"UNTESTED"}
(r/"logs/monterey-proc-ident-source.json").write_text(json.dumps(j,indent=2)+"\n")
print(json.dumps(j,indent=2))
