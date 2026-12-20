#include <mach/mach.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
typedef mach_port_t io_service_t;
typedef mach_port_t io_connect_t;
typedef struct __CFDictionary *CFDictionaryRef;
static CFDictionaryRef (*pIOServiceMatching)(const char *);
static io_service_t (*pIOServiceGetMatchingService)(mach_port_t, CFDictionaryRef);
static kern_return_t (*pIOServiceOpen)(io_service_t, task_port_t, uint32_t, io_connect_t *);
static kern_return_t (*pIOServiceClose)(io_connect_t);
static kern_return_t (*pIOObjectRelease)(mach_port_t);
int main(int argc, char **argv) {
  if (argc == 2 && strcmp(argv[1], "--uid88") == 0 && setuid(88) != 0) {
    perror("setuid(88)"); return 5;
  }
  printf("IOFB_PROBE uid=%u euid=%u\n", (unsigned)getuid(), (unsigned)geteuid());
  void *h = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", RTLD_NOW);
  if (!h) { printf("IOFB_PROBE dlopen failed: %s\n", dlerror()); return 2; }
  *(void **)(&pIOServiceMatching) = dlsym(h, "IOServiceMatching");
  *(void **)(&pIOServiceGetMatchingService) = dlsym(h, "IOServiceGetMatchingService");
  *(void **)(&pIOServiceOpen) = dlsym(h, "IOServiceOpen");
  *(void **)(&pIOServiceClose) = dlsym(h, "IOServiceClose");
  *(void **)(&pIOObjectRelease) = dlsym(h, "IOObjectRelease");
  if (!pIOServiceMatching || !pIOServiceGetMatchingService || !pIOServiceOpen || !pIOServiceClose || !pIOObjectRelease) {
    printf("IOFB_PROBE missing IOKit symbols\n"); return 3;
  }
  CFDictionaryRef matching = pIOServiceMatching("IOGOPFramebuffer");
  io_service_t service = pIOServiceGetMatchingService(MACH_PORT_NULL, matching);
  if (!service) { printf("IOFB_PROBE framebuffer service not found\n"); return 4; }
  io_connect_t conn = MACH_PORT_NULL;
  kern_return_t kr = pIOServiceOpen(service, mach_task_self(), 0, &conn);
  printf("IOFB_PROBE service=%u type=0 IOServiceOpen=0x%08x connect=%u\n", service, (unsigned)kr, conn);
  if (kr == KERN_SUCCESS) {
    kern_return_t close_kr = pIOServiceClose(conn);
    printf("IOFB_PROBE IOServiceClose=0x%08x\n", (unsigned)close_kr);
  }
  pIOObjectRelease(service);
  return kr == KERN_SUCCESS ? 0 : 1;
}