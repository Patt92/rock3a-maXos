from pathlib import Path
r=Path("/mnt/build/ravynOS");p=r/"tools/mac-v80-probe.c";s=p.read_text()
s=s.replace("#include <IOKit/IOKitLib.h>",r'''#include <dlfcn.h>
/* Exact user IOKitLib prototypes from pinned Kernel/IOKitUser/IOKitLib.h.
 * Runtime-load the genuine guest framework; lab SDK lacks its public headers. */
typedef mach_port_t io_service_t;
typedef mach_port_t io_connect_t;
struct __CFDictionary;
static struct __CFDictionary *(*IOServiceMatching)(const char *);
static io_service_t (*IOServiceGetMatchingService)(mach_port_t,const struct __CFDictionary *);
static kern_return_t (*IOServiceOpen)(io_service_t,task_port_t,uint32_t,io_connect_t *);
static kern_return_t (*IOServiceClose)(io_connect_t);
static kern_return_t (*IOObjectRelease)(mach_port_t);
#define kIOMasterPortDefault MACH_PORT_NULL
#define kIOReturnNotFound ((kern_return_t)0xe00002f0)
#define kIOReturnNotPermitted ((kern_return_t)0xe00002e2)
#define kIOReturnUnsupported ((kern_return_t)0xe00002c7)
''')
s=s.replace(' io_service_t service=IOServiceGetMatchingService',r''' void *iokit=dlopen("/System/Library/Frameworks/IOKit.framework/IOKit",RTLD_NOW|RTLD_LOCAL);
#define RESOLVE(name) do{void *sym=iokit?dlsym(iokit,#name):0;memcpy(&name,&sym,sizeof(name));}while(0)
 RESOLVE(IOServiceMatching);RESOLVE(IOServiceGetMatchingService);RESOLVE(IOServiceOpen);RESOLVE(IOServiceClose);RESOLVE(IOObjectRelease);
 io_service_t service=IOServiceMatching&&IOServiceGetMatchingService&&IOServiceOpen&&IOServiceClose&&IOObjectRelease?IOServiceGetMatchingService''')
s=s.replace('IOServiceMatching("RavynMacPolicyProbe"));','IOServiceMatching("RavynMacPolicyProbe")):MACH_PORT_NULL;')
s=s.replace("if(connection)IOServiceClose(connection);if(service)IOObjectRelease(service);","if(connection)IOServiceClose(connection);if(service)IOObjectRelease(service);if(iokit)dlclose(iokit);")
p.write_text(s)
p=r/"tools/build-mac-v80-operations-probe.py";s=p.read_text().replace('cmd += ["-framework","IOKit","-framework","CoreFoundation"]\n','');p.write_text(s)
