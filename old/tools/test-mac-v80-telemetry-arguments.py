from pathlib import Path
import subprocess,json,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/mac-v80-telemetry-argument-tests";w.mkdir(exist_ok=True);stub=w/"include/security";stub.mkdir(parents=True,exist_ok=True)
s=(r/"build/mac-v80-operations-argument-tests/include/security/mac_policy.h").read_text();(stub/"mac_policy.h").write_text("struct thread;\n"+s)
code=(r/"build/mac-v80-operations-argument-tests/test.c").read_text()
a=code.index("#define MAC_CHECK_ABI_ONE");b=code.index("static struct mac_policy_ops old;",a)
actual=(x/"security/mac_internal.h").read_text();ma=actual.index("#define MAC_CHECK_ABI_ONE");mb=actual.index("#define MAC_CHECK(check,",ma);code=code[:a]+actual[ma:mb]+code[b:]
insert=r'''
static int payload=0x7150;
static void telemetry(struct thread*t,int err,const void*data,size_t length){
 assert(t==(struct thread*)&process);
 if(err==0)assert(data==&payload&&length==sizeof(payload)&&*(const int*)data==0x7150);
 else assert(err==EIO&&data==0&&length==0);
 nc++;
}
'''
code=code.replace("int main(void){",insert+"\nint main(void){")
insert=r'''
 old.mpo_socketpeer_label_externalize=legacy_poison;
 modern.mpo_thread_telemetry=telemetry;
 for(int mode=0;mode<3;mode++){
 reset(mode);MAC_PERFORM_V80(thread_telemetry,((struct thread*)&process,0,&payload,sizeof(payload)));assert(nc==1&&oc==0&&busy==1&&unbusy==1);checks++;
 reset(mode);MAC_PERFORM_V80(thread_telemetry,((struct thread*)&process,EIO,0,0));assert(nc==1&&oc==0&&busy==1&&unbusy==1);checks++;
 reset(mode);modern.mpo_thread_telemetry=0;MAC_PERFORM_V80(thread_telemetry,((struct thread*)&process,EIO,0,0));assert(nc==0&&oc==0&&busy==1&&unbusy==1);checks++;modern.mpo_thread_telemetry=telemetry;
 }
'''
code=code.replace(' printf("MAC_V80_OPERATIONS_ARGUMENT_RESULT',insert+'\n printf("MAC_V80_TELEMETRY_ARGUMENT_RESULT')
p=w/"test.c";p.write_text(code)
cmd=["cc","-std=c11","-Wall","-Wextra","-Werror","-O2","-fsanitize=undefined","-I"+str(w/"include"),"-I"+str(x),str(p),"-o",str(w/"test")]
t=subprocess.run(cmd,capture_output=True,text=True);assert t.returncode==0,t.stderr
t=subprocess.run([str(w/"test")],capture_output=True,text=True)
j={"command":cmd,"exit_code":t.returncode,"stdout":t.stdout,"stderr":t.stderr,"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"scope":"actual macros and callback typedefs with modeled opaque objects/list lifetime;102 previous cases plus9 modern telemetry perform/error/NULL cases; no native concurrent unload coverage"}
(r/"logs/monterey-mac-v80-telemetry-argument-tests.json").write_text(json.dumps(j,indent=2)+"\n");print(json.dumps(j,indent=2));assert t.returncode==0
