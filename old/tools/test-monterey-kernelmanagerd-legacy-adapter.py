#!/usr/bin/env python3
"""Host tests of extracted adapter bodies with mocked kernel containers/services.

This checks the actual new C++ control flow, not kernel ABI/runtime behavior.
Each scenario gets fresh process-local one-shot state. Native object layout,
real entitlements, catalogue matching, and readiness still require guest tests.
"""
from pathlib import Path
import json
import subprocess

ROOT = Path('/mnt/build/ravynOS')
XNU = ROOT / 'src/ravynos/Kernel/xnu'
OUT = ROOT / 'build/monterey-kernelmanagerd-legacy-adapter-host-tests'
OUT.mkdir(exist_ok=True)
source = (XNU / 'libkern/c++/OSKext.cpp').read_text()
service = (XNU / 'iokit/Kernel/IOService.cpp').read_text()


def body(text, marker):
    start = text.index(marker)
    opening = text.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


functions = [body(source, name) for name in (
    'static bool\n_OSKextHasTrueEntitlement(',
    'OSKext *\nOSKext::withLegacyCodelessInfo(',
    'bool\nOSKext::initWithLegacyCodelessInfo(',
    'OSReturn\nOSKext::handleLegacyDaemonStartup(',
    'boolean_t\nOSKext::updateExcludeList(',
)]
guard = body(service, 'void\nIOService::kextdLaunched(')
dispatch = body(source, '\tif (predicate->isEqualTo("DaemonReady") || predicate->isEqualTo("loadfilesetkc"))')

prelude = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <thread>
#include <vector>
using OSReturn = int32_t;
using UInt32 = uint32_t;
using boolean_t = bool;
using OSKextVersion = int64_t;
#define libkern_kext_err(x) static_cast<int32_t>(0xdc008000U | (x))
constexpr OSReturn kOSReturnSuccess=0, kOSKextReturnUnsupported=libkern_kext_err(9),
 kOSKextReturnInvalidArgument=libkern_kext_err(5), kOSKextReturnDisabled=libkern_kext_err(7),
 kOSKextReturnNotPrivileged=libkern_kext_err(6), kOSKextReturnNoMemory=libkern_kext_err(1),
 kOSKextReturnInternalError=libkern_kext_err(2), kIOReturnNotReady=static_cast<int32_t>(0xe00002d8U);
constexpr int HOST_PRIV_NULL=0;
const char *kCFBundleIdentifierKey="CFBundleIdentifier", *kCFBundlePackageTypeKey="CFBundlePackageType",
 *kIOKitPersonalitiesKey="IOKitPersonalities", *kKextRequestArgumentsKey="Arguments",
 *kIOPersonalityPublisherKey="IOPersonalityPublisher", *kCFBundleVersionKey="CFBundleVersion";
struct OSObject { int releases=0; virtual ~OSObject(){}; bool init(){return true;} void release(){releases++;} };
struct OSString:OSObject { std::string v; OSString(std::string x):v(x){} unsigned getLength(){return v.size();}
 const char *getCStringNoCopy(){return v.c_str();} bool isEqualTo(const char *x){return v==x;} };
struct OSNumber:OSObject { uint64_t v; OSNumber(uint64_t x):v(x){} uint64_t unsigned64BitValue(){return v;} };
struct OSBoolean:OSObject {};
OSBoolean trueObject,falseObject; OSBoolean *kOSBooleanTrue=&trueObject,*kOSBooleanFalse=&falseObject;
#define OSDynamicCast(type,value) dynamic_cast<type *>(value)
#define OSSafeReleaseNULL(value) do {if(value){(value)->release();(value)=nullptr;}} while(0)
bool failCopyAll=false, failExcludeCopy=false;
struct OSDictionary:OSObject {
 std::map<std::string,OSObject*> entries;
 OSObject *getObject(const char *key){auto it=entries.find(key);return it==entries.end()?nullptr:it->second;}
 OSObject *getObject(OSString *key){return getObject(key->getCStringNoCopy());}
 void removeObject(const char *key){entries.erase(key);}
 void setObject(const char *key,OSObject *value){entries[key]=value;}
 OSObject *copyCollection(){auto d=new OSDictionary;for(auto [k,v]:entries){auto child=dynamic_cast<OSDictionary*>(v);
  d->setObject(k.c_str(),child?child->copyCollection():v);}return d;}
 static OSDictionary *withDictionary(OSDictionary *input,int){return failExcludeCopy?nullptr:dynamic_cast<OSDictionary*>(input->copyCollection());}
};
struct OSArray:OSObject {std::vector<OSObject*> entries;unsigned getCount(){return entries.size();}
 OSObject *getObject(unsigned i){return entries.at(i);}void removeObject(unsigned i){entries.erase(entries.begin()+i);} };
struct OSCollectionIterator:OSObject {std::vector<OSString*> keys;size_t cursor=0;
 static OSCollectionIterator *withCollection(OSDictionary*d){auto it=new OSCollectionIterator;
  for(auto [k,v]:d->entries){it->keys.push_back(new OSString(k));}return it;}
 OSObject *getNextObject(){return cursor<keys.size()?keys[cursor++]:nullptr;} };
OSDictionary *sKextsByID=new OSDictionary, *sExcludeListByID=new OSDictionary;
int64_t sExcludeListVersion=1;
void *sKextLock=nullptr;
void IORecursiveLockLock(void*){}void IORecursiveLockUnlock(void*){}
int64_t OSKextParseVersionString(const char *text){return strtoll(text,nullptr,10);}
bool sLoadEnabled=true,sKextdActive=false;
int registered=0,excluded=0;
OSArray *catalogueInput=new OSArray;
std::atomic<int> busyDrops{0},resources{0},deferredMatches{0};
std::vector<std::string> sequence;
struct RootService {void adjustBusy(int value){assert(value==-1);busyDrops++;sequence.push_back("busy");}} root;
struct IOService {static void kextdLaunched();static void startDeferredMatches(){deferredMatches++;sequence.push_back("deferred");}
 static RootService *getServiceRoot(){return &root;} static void publishUserResource(int){resources++;sequence.push_back("resource");}};
int gIOResourceIOKitKey=1;
#define NO_KEXTD 0
#define IOServiceTrace(...) ((void)0)
bool OSCompareAndSwap(uint32_t oldValue,uint32_t newValue,volatile uint32_t *address){
 return __atomic_compare_exchange_n(address,&oldValue,newValue,false,__ATOMIC_SEQ_CST,__ATOMIC_SEQ_CST);}
struct Catalogue {int calls=0;unsigned count=0;bool succeeds=true;
 bool addDrivers(OSArray *array,bool match){assert(match);calls++;count=array->getCount();sequence.push_back("publish");return succeeds;}} catalogue;
Catalogue *gIOCatalogue=&catalogue;
struct OSKext:OSObject {
 using super=OSObject; OSDictionary *infoDict=nullptr;int64_t version=2;
 static OSKext *withLegacyCodelessInfo(OSDictionary*);bool initWithLegacyCodelessInfo(OSDictionary*);
 static OSReturn handleLegacyDaemonStartup(OSDictionary*);
 bool setInfoDictionaryAndPath(OSDictionary*d,OSString*){infoDict=d;return dynamic_cast<OSString*>(getPropertyForHostArch(kCFBundleIdentifierKey))!=nullptr;}
 OSObject *getPropertyForHostArch(const char *key){auto arch=infoDict->getObject((std::string(key)+"_x86_64").c_str());return arch?arch:infoDict->getObject(key);}
 const char *getIdentifierCString(){auto id=dynamic_cast<OSString*>(getPropertyForHostArch(kCFBundleIdentifierKey));return id?id->getCStringNoCopy():nullptr;}
 bool isDriverKit(){auto p=dynamic_cast<OSString*>(getPropertyForHostArch(kCFBundlePackageTypeKey));return p&&p->isEqualTo("DEXT");}
 bool declaresExecutable(){return !isDriverKit()&&getPropertyForHostArch("CFBundleExecutable");}
 bool isKernelComponent(){return getPropertyForHostArch("OSKernelResource")==kOSBooleanTrue;}
 bool registerIdentifier(){registered++;sKextsByID->setObject(getIdentifierCString(),this);return true;}
 static bool updateExcludeList(OSDictionary*);
 static OSArray *copyAllKextPersonalities(bool){return failCopyAll?nullptr:catalogueInput;}
 static void setKextdActive(){sKextdActive=true;}static void setDeferredLoadSucceeded(bool success){assert(success);}
};
int bootValue=1;bool bootPresent=true;
bool PE_parse_boot_argn(const char*,int *out,size_t){*out=bootValue;return bootPresent;}
OSObject *entitlement=nullptr,*restricted=nullptr;
int current_task(){return 1;}
struct IOUserClient {static OSObject *copyClientEntitlement(int,const char *key){return strstr(key,"only-bootkc")?restricted:entitlement;}};
'''

tests = r'''
OSDictionary *record(const char *name="com.test.legacy",const char *package="KEXT",const char *path="/Library/Extensions/Legacy.kext"){
 auto r=new OSDictionary;r->setObject("CFBundleIdentifier",new OSString(name));r->setObject("CFBundlePackageType",new OSString(package));
 r->setObject("_CodelessKextBundlePath",new OSString(path));r->setObject("CFBundleVersion",new OSString("2"));return r;}
OSDictionary *request(OSArray *array=nullptr){auto r=new OSDictionary;auto args=new OSDictionary;
 args->setObject("Codeless Personalities",array?array:new OSArray);r->setObject("Arguments",args);return r;}
OSDictionary *args(OSDictionary*r){return dynamic_cast<OSDictionary*>(r->getObject("Arguments"));}
void pending(){assert(!sKextdActive&&busyDrops==0&&resources==0&&catalogue.calls==0);}
void complete(){assert(sKextdActive&&busyDrops==1&&resources==1&&deferredMatches==1&&catalogue.calls==1);
 assert(sequence==std::vector<std::string>({"publish","deferred","busy","resource"}));}
int main(int argc,char**argv){assert(argc==2);std::string mode=argv[1];OSString ready("DaemonReady");
 if(mode=="auth"){
  auto r=request();assert(dispatch(1,&ready,r)==kOSKextReturnNotPrivileged);
  entitlement=kOSBooleanFalse;assert(dispatch(1,&ready,r)==kOSKextReturnNotPrivileged);
  OSNumber number(1);entitlement=&number;assert(dispatch(1,&ready,r)==kOSKextReturnNotPrivileged);assert(number.releases==1);
  OSString text("true");entitlement=&text;assert(dispatch(1,&ready,r)==kOSKextReturnNotPrivileged);assert(text.releases==1);
  entitlement=kOSBooleanTrue;assert(dispatch(0,&ready,r)==kOSKextReturnNotPrivileged);
  restricted=kOSBooleanTrue;assert(dispatch(1,&ready,r)==kOSKextReturnNotPrivileged);
  restricted=nullptr;assert(dispatch(1,&ready,r)==kIOReturnNotReady);
  bootPresent=false;assert(dispatch(1,&ready,r)==kOSKextReturnUnsupported);
  bootPresent=true;bootValue=0;assert(dispatch(1,&ready,r)==kOSKextReturnUnsupported);pending();
 }else if(mode=="constructor"){
  auto reject=[](OSDictionary*r){int before=registered;assert(!OSKext::withLegacyCodelessInfo(r));assert(registered==before);};
  reject(record(""));reject(record("bad","DEXT","/Library/Extensions/Fake.kext"));reject(record("bad","KEXT","relative.kext"));
  reject(record("bad","KEXT","/Library/Extensions/Fake.dext"));
  for(auto key:{"CFBundleExecutable","CFBundleExecutable_x86_64","CFBundleUEXTExecutable"}){auto r=record();r->setObject(key,new OSString("Code"));reject(r);}
  for(auto key:{"OSKernelResource","OSBundleRequireExplicitLoad"}){auto r=record();r->setObject(key,kOSBooleanTrue);reject(r);}
  auto malformed=record();auto personalities=new OSDictionary;personalities->setObject("bad",new OSNumber(1));malformed->setObject("IOKitPersonalities",personalities);reject(malformed);
  for(auto key:{"IOUserClass","IOUserServerName"}){auto r=record();auto p=new OSDictionary;auto entry=new OSDictionary;entry->setObject(key,new OSString("Driver"));p->setObject("driver",entry);r->setObject("IOKitPersonalities",p);reject(r);}
  assert(OSKext::withLegacyCodelessInfo(record()));assert(registered==1);
  reject(record("com.apple.driver.KextExcludeList"));auto exclude=record("com.apple.driver.KextExcludeList");exclude->setObject("OSKextExcludeList",new OSDictionary);
  assert(OSKext::withLegacyCodelessInfo(exclude));assert(sExcludeListVersion==2&&registered==2);
 }else if(mode=="mixed"){
  auto records=new OSArray;records->entries.push_back(record("com.apple.driver.AppleMobileDevice"));
  auto exclude=record("com.apple.driver.KextExcludeList");exclude->setObject("OSKextExcludeList",new OSDictionary);records->entries.push_back(exclude);
  for(int i=0;i<12;i++)records->entries.push_back(record("com.test.dext","DEXT","/System/Library/DriverExtensions/Driver.dext"));
  auto native=new OSDictionary;native->setObject("CFBundleIdentifier",new OSString("com.native"));catalogueInput->entries.push_back(native);
  auto dext=new OSDictionary;dext->setObject("IOUserClass",new OSString("Driver"));catalogueInput->entries.push_back(dext);
  auto r=request(records);args(r)->setObject("PageableKCName",new OSString("/System/Library/KernelCollections/SystemKernelExtensions.kc"));args(r)->setObject("Enable DriverKit Shared Region",new OSNumber(1));
  assert(OSKext::handleLegacyDaemonStartup(r)==libkern_kext_err(0x1d));assert(registered==2&&sExcludeListVersion==2&&catalogue.count==1);complete();
  assert(OSKext::handleLegacyDaemonStartup(request())==libkern_kext_err(0x1d));assert(registered==2);IOService::kextdLaunched();complete();
 }else if(mode=="badargs"){
  assert(OSKext::handleLegacyDaemonStartup(new OSDictionary)==kOSKextReturnInvalidArgument);
  for(auto key:{"PageableKCName","AuxKCName","Enable DriverKit Shared Region"}){auto r=request();args(r)->setObject(key,new OSString("wrong"));if(strcmp(key,"Enable DriverKit Shared Region"))args(r)->setObject(key,new OSNumber(1));assert(OSKext::handleLegacyDaemonStartup(r)==kOSKextReturnInvalidArgument);}
  auto wrongFlag=request();args(wrongFlag)->setObject("Enable DriverKit Shared Region",new OSNumber(2));assert(OSKext::handleLegacyDaemonStartup(wrongFlag)==kOSKextReturnInvalidArgument);
  auto malformed=new OSArray;malformed->entries.push_back(new OSString("bad"));assert(OSKext::handleLegacyDaemonStartup(request(malformed))==kOSKextReturnInvalidArgument);
  auto over=new OSArray;over->entries.resize(257,new OSDictionary);assert(OSKext::handleLegacyDaemonStartup(request(over))==kOSKextReturnInvalidArgument);pending();
  auto valid=request();args(valid)->setObject("Enable DriverKit Shared Region",new OSNumber(0));assert(OSKext::handleLegacyDaemonStartup(valid)==0);complete();
 }else if(mode=="publication-failure"||mode=="allocation-failure"){
  if(mode=="publication-failure")catalogue.succeeds=false;else failCopyAll=true;
  auto expected=mode=="publication-failure"?kOSKextReturnInternalError:kOSKextReturnNoMemory;
  assert(OSKext::handleLegacyDaemonStartup(request())==expected);assert(!sKextdActive&&busyDrops==0&&resources==0);
  int calls=catalogue.calls;catalogue.succeeds=true;failCopyAll=false;
  assert(OSKext::handleLegacyDaemonStartup(request())==expected);assert(catalogue.calls==calls&&!sKextdActive&&busyDrops==0);
 }else if(mode=="race"){
  std::vector<std::thread> workers;for(int i=0;i<64;i++)workers.emplace_back([]{for(int n=0;n<1000;n++)IOService::kextdLaunched();});
  for(auto&t:workers){t.join();}assert(busyDrops==1&&resources==1&&deferredMatches==1);
 }else if(mode=="aux-errors"){
  auto r=request();args(r)->setObject("PageableKCName",new OSString("system"));args(r)->setObject("AuxKCName",new OSString("aux"));
  assert(OSKext::handleLegacyDaemonStartup(r)==libkern_kext_err(0x1f));complete();
 }else if(mode=="excludelist-oom"){
  auto r=record("com.apple.driver.KextExcludeList");r->setObject("OSKextExcludeList",new OSDictionary);
  auto before=sExcludeListByID;failExcludeCopy=true;assert(!OSKext::updateExcludeList(r));
  assert(sExcludeListByID==before&&sExcludeListVersion==1&&before->releases==0);
  failExcludeCopy=false;assert(OSKext::updateExcludeList(r));assert(sExcludeListByID!=before&&sExcludeListVersion==2&&before->releases==1);
 }else{assert(false);}printf("PASS %s\n",argv[1]);
}
'''

code = prelude + '\n' + guard + '\n' + '\n'.join(functions)
code += '\nOSReturn handleLegacyDaemonStartup(OSDictionary*r){return OSKext::handleLegacyDaemonStartup(r);}\n'
code += '\nOSReturn dispatch(int hostPriv,OSString *predicate,OSDictionary *requestDict){OSReturn result=kOSKextReturnInvalidArgument;\n'
code += dispatch + '\nreturn result;}\n' + tests
cpp = OUT / 'adapter-host-test.cpp'
binary = OUT / 'adapter-host-test'
cpp.write_text(code)
subprocess.run(['c++', '-std=c++17', '-O1', '-Wall', '-Wextra', '-pthread', str(cpp), '-o', str(binary)], check=True)
results = {}
for scenario in ('auth', 'constructor', 'mixed', 'badargs', 'publication-failure',
                 'allocation-failure', 'race', 'aux-errors', 'excludelist-oom'):
    run = subprocess.run([str(binary), scenario], text=True, capture_output=True)
    results[scenario] = {'exit': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr}
report = {'scope': 'extracted production bodies, mocked kernel APIs; no VM execution', 'scenarios': results,
          'passed': all(result['exit'] == 0 for result in results.values())}
(ROOT / 'logs/monterey-kernelmanagerd-legacy-adapter-host-tests-20261022.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({'passed': report['passed'], 'scenario_exits': {key: value['exit'] for key, value in results.items()}}, indent=2))
raise SystemExit(0 if report['passed'] else 1)
