from pathlib import Path
import json,shutil
r=Path("/mnt/build/ravynOS");b=r/"build/monterey-iokit-allocator-probe-before";b.mkdir()
paths=[r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp",r/"tools/mac-v80-probe.c",r/"tools/prelink-drivers.py"]
for p in paths:shutil.copy2(p,b/p.name)
j=json.loads((r/"logs/monterey-allocator-donor-audit.json").read_text())
print("Example variable:",j["variable_descriptors"][0])
cpp=r'''
struct lab_fixed_descriptor {
 void *zone,*stats;const char *name;void *next;const char *signature;
 uint32_t flags,size;void *unused1,*unused2;
};
struct lab_variable_descriptor {
 uint16_t version,header_size;uint32_t type_size;void *stats;const char *name;void *next;
 uint16_t heap_start;uint8_t zones[20];const char *header_signature,*type_signature;uint32_t flags;
};
static_assert(sizeof(lab_fixed_descriptor)==64,"fixed ABI");
static_assert(sizeof(lab_variable_descriptor)==80,"variable ABI");
extern "C" void *lab_alloc_fixed(lab_fixed_descriptor *) __asm("_IOMallocTypeImpl");
extern "C" void lab_free_fixed(lab_fixed_descriptor *,void *) __asm("_IOFreeTypeImpl");
extern "C" void *lab_alloc_variable(lab_variable_descriptor *,vm_size_t) __asm("_IOMallocTypeVarImpl");
extern "C" void lab_free_variable(lab_variable_descriptor *,void *,vm_size_t) __asm("_IOFreeTypeVarImpl");
extern "C" void *lab_alloc_data(vm_size_t) __asm("_IOMallocData");
extern "C" void lab_free_data(void *,vm_size_t) __asm("_IOFreeData");
extern "C" boolean_t ravyn_kalloc_is_data(void *);
static lab_fixed_descriptor fixed_descriptors[]={
'''
q=lambda s:"NULL" if s is None else json.dumps(s)
for d in j["fixed_descriptors"]:
 cpp+="{0,0,"+q(d["name"])+",0,"+q(d["signature"])+","+d["flags"]+","+str(d["size"])+",0,0},\n"
cpp+="};\nstatic lab_variable_descriptor variable_descriptors[]={\n"
for d in j["variable_descriptors"]:
 # Exact donor mirror scalar fields; pointer values refer to lab static strings.
 cpp+="{1,0,"+str(d["size_type"] if "size_type" in d else d.get("type_size",d.get("element_size",0)))+",0,"+q(d["name"])+",0,0,{0},"+q(d.get("header_signature",""))+","+q(d.get("type_signature",""))+","+d["flags"]+"},\n"
cpp+=r'''
};
static bool allocator_zero(void *p,vm_size_t n) {
 if(!p)return false;
 for(vm_size_t i=0;i<n;i++)if(((unsigned char *)p)[i])return false;
 return true;
}
static void allocator_check(bool ok,int &checks,int &failures,const char *name,int index){
 checks++;failures+=!ok;if(!ok)IOLog("RAVYN-ALLOCATOR_FAIL name=%s index=%d\n",name,index);
}
static int allocator_probe(user_addr_t output){
 int checks=0,failures=0;
 for(unsigned i=0;i<sizeof(fixed_descriptors)/sizeof(fixed_descriptors[0]);i++){
  lab_fixed_descriptor *d=&fixed_descriptors[i];void *p=lab_alloc_fixed(d);
  allocator_check(p&&allocator_zero(p,d->size),checks,failures,"fixed_zero",i);
  allocator_check(p&&!ravyn_kalloc_is_data(p),checks,failures,"fixed_default_fallback",i);
  if(p){memset(p,0xa5,d->size);lab_fixed_descriptor other=*d;other.name="distinct free descriptor";lab_free_fixed(&other,p);}
 }
 for(unsigned i=0;i<sizeof(variable_descriptors)/sizeof(variable_descriptors[0]);i++){
  lab_variable_descriptor *d=&variable_descriptors[i];
  const vm_size_t sizes[]={0,1,15,16,17,79,128,513,8192,8193,65553};
  for(unsigned n=0;n<sizeof(sizes)/sizeof(sizes[0]);n++){
   vm_size_t size=sizes[n];void *p=lab_alloc_variable(d,size);
   allocator_check(p&&allocator_zero(p,size),checks,failures,"variable_zero",i);
   allocator_check(p&&(!!ravyn_kalloc_is_data(p)==!!(d->flags&8)),checks,failures,"variable_heap",i);
   if(p){memset(p,0x5a,size);lab_variable_descriptor other=*d;other.name="distinct variable free";lab_free_variable(&other,p,size);}
  }
  allocator_check(lab_alloc_variable(d,1ULL<<63)==NULL,checks,failures,"variable_overflow",i);
  lab_free_variable(d,NULL,1ULL<<63);
 }
 const vm_size_t sizes[]={0,1,15,16,17,47,48,49,79,80,81,127,128,129,511,512,513,1024,2048,4096,8192,8193,65553,1048576};
 for(unsigned n=0;n<sizeof(sizes)/sizeof(sizes[0]);n++){
  vm_size_t size=sizes[n];void *p=lab_alloc_data(size);
  allocator_check(p&&ravyn_kalloc_is_data(p),checks,failures,"data_storage",n);
  if(p){memset(p,0xc3,size);allocator_check(size==0||((unsigned char *)p)[size-1]==0xc3,checks,failures,"data_real_bytes",n);lab_free_data(p,size);}
 }
 allocator_check(lab_alloc_data(1ULL<<63)==NULL,checks,failures,"data_overflow",0);
 lab_free_data(NULL,1ULL<<63);lab_free_fixed(NULL,NULL);lab_free_variable(NULL,NULL,1ULL<<63);
 for(unsigned round=0;round<40;round++){
  lab_variable_descriptor *d=&variable_descriptors[0];void *p=lab_alloc_variable(d,113);
  allocator_check(p&&allocator_zero(p,113),checks,failures,"reused_zero",round);
  if(p){memset(p,0xa5,113);lab_free_variable(d,p,113);}
 }
 int result[4]={checks,failures,(int)(sizeof(fixed_descriptors)/sizeof(fixed_descriptors[0])),(int)(sizeof(variable_descriptors)/sizeof(variable_descriptors[0]))};
 IOLog("RAVYN-ALLOCATOR_RESULT checks=%d failures=%d fixed=%d variable=%d\n",result[0],result[1],result[2],result[3]);
 return copyout(result,output,sizeof(result));
}
'''
p=paths[0];s=p.read_text();anchor="static volatile SInt32 syscall_effects;";assert s.count(anchor)==1;s=s.replace(anchor,cpp+"\n"+anchor)
anchor="    if(!target(p))return EPERM;";assert s.count(anchor)==1;s=s.replace(anchor,anchor+"\n    if(callnum==750)return allocator_probe(arg);");p.write_text(s)
p=paths[1];s=p.read_text();needle=' printf("MACV80_RESULT checks=%d failures=%d\\n",checks,failures);return failures?1:0;';assert s.count(needle)==1
s=s.replace(needle,r'''
 int allocator_results[4]={0};rc=filter_cmd(750,allocator_results);
 opcheck("real_iokit_allocators",rc==0&&allocator_results[0]>500&&allocator_results[1]==0&&allocator_results[2]==66&&allocator_results[3]==17,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE allocators checks=%d failures=%d fixed=%d variable=%d\n",allocator_results[0],allocator_results[1],allocator_results[2],allocator_results[3]);
'''+needle);p.write_text(s)
p=paths[2];s=p.read_text();needle='parser.add_argument("--monterey-mach-filter", action="store_true", help="Expose implemented Mach/KOBJ filter registration and index KPIs")';assert needle in s
s=s.replace(needle,needle+'\nparser.add_argument("--monterey-iokit-allocator", action="store_true", help="Expose implemented external typed/data allocation APIs and read-only data ownership diagnostic")')
needle='        names = []';assert s.count(needle)==1
s=s.replace(needle,needle+'\n        if info["CFBundleIdentifier"] == "com.apple.kpi.iokit" and options.monterey_iokit_allocator:\n            names += ["_IOMallocData", "_IOFreeData", "_IOMallocTypeImpl", "_IOFreeTypeImpl", "_IOMallocTypeVarImpl", "_IOFreeTypeVarImpl"]')
needle='        if info["CFBundleIdentifier"] == "com.apple.kpi.private":';assert s.count(needle)==1
s=s.replace(needle,needle+'\n            if options.monterey_iokit_allocator:\n                names += ["_ravyn_kalloc_is_data"]')
p.write_text(s)
print("Native allocator diagnostic appended; all83 exact donor metadata cases represented.")