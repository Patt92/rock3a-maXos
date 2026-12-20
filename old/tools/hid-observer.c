/* Temporary, read-only Catalina HID event observer. Private API entry points
 * are resolved from the installed Apple framework; no substitute framework.
 * Callback signature follows Apple's IOHIDEventSystemMonitor.c. */
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>

static void (*show)(const void *);
static uint32_t (*event_type)(const void *);
static uint64_t (*event_time)(const void *);
static unsigned count;

static void event_callback(void *target, void *context, void *sender, void *event)
{
    (void)target; (void)context; (void)sender;
    printf("EVENT %u type=%u time=%llu\n", ++count, event_type(event),
           (unsigned long long)event_time(event));
    show(event);
    fflush(stdout);
}

static void *symbol(void *library, const char *name)
{
    void *p = dlsym(library, name);
    if (!p) { fprintf(stderr, "missing %s: %s\n", name, dlerror()); exit(2); }
    return p;
}

int main(void)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    void *cf = dlopen("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation", RTLD_NOW);
    void *io = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", RTLD_NOW);
    if (!cf || !io) { fprintf(stderr, "dlopen: %s\n", dlerror()); return 2; }
    show = symbol(cf, "CFShow");
    event_type = symbol(io, "IOHIDEventGetType");
    event_time = symbol(io, "IOHIDEventGetTimeStamp");
    void *(*create)(const void *) = symbol(io, "IOHIDEventSystemClientCreate");
    void (*register_callback)(void *, void (*)(void *, void *, void *, void *), void *, void *) =
        symbol(io, "IOHIDEventSystemClientRegisterEventCallback");
    void (*schedule)(void *, void *, const void *) = symbol(io, "IOHIDEventSystemClientScheduleWithRunLoop");
    void *(*current_loop)(void) = symbol(cf, "CFRunLoopGetCurrent");
    int (*run)(const void *, double, unsigned char) = symbol(cf, "CFRunLoopRunInMode");
    const void *mode = *(const void **)symbol(cf, "kCFRunLoopDefaultMode");
    void *client = create(NULL);
    if (!client) { fprintf(stderr, "HID client creation failed\n"); return 3; }
    printf("HID observer ready; collecting 60 seconds\n");
    register_callback(client, event_callback, NULL, NULL);
    schedule(client, current_loop(), mode);
    run(mode, 60.0, 0);
    printf("HID observer finished: %u events\n", count);
    return 0;
}
