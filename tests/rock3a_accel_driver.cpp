// Publish the real MalumRock3aAccelerator through modeled IOKit KPIs. One process per case
// because publish() deliberately allows a single attempt per boot.
#include "rock3a/accel_rk3568.hpp"
#include "vma2_kpi.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
using namespace ravyn;
#define CHECK(x)                                                                                             \
    do {                                                                                                     \
        if (!(x)) {                                                                                          \
            std::fprintf(stderr, "%d: %s\n", __LINE__, #x);                                                  \
            std::abort();                                                                                    \
        }                                                                                                    \
    } while (0)
namespace ravyn {
struct OSMetaClass {
    uint64_t methods;
};
struct IOService {
    uint64_t *methods;
};
} // namespace ravyn
namespace {
IOService resources{};
IOService *instance;
std::map<std::string, std::string> strings;
std::map<std::string, uint64_t> numbers;
std::string log_text, loaded;
const OSMetaClass *constructed_meta;
unsigned attached, detached, registered, class_size = 0x300, kext_error;
bool start_ok = true, no_resources;
int pre_handle;
} // namespace
extern "C" {
extern const OSMetaClass kpi_gMetaClass_IOAccelerator{7};
extern const uint64_t kpi_vtable_OSMetaClass[kpi::kVtableSlotsOSMetaClass + 2]{};
extern const uint64_t kpi_vtable_IOAccelerator[kpi::kVtableSlotsIOAccelerator + 2]{0, 0, 0x1111, 0x2222, 0x3333};
void *kpi_IOMallocData(size_t n) {
    return std::malloc(n);
}
void kpi_IOFreeData(void *p, size_t) {
    std::free(p);
}
void ravyn_darwin_iolog_tramp(const char *, const uint64_t *, size_t) {}
void ravyn_mlog_klog(const char *fmt, const uint64_t *args, size_t count) {
    log_text += fmt;
    if (count == 1) log_text += reinterpret_cast<const char *>(args[0]); // the single %s reason
}
IOService *kpi_IOService_getResourceService() {
    return no_resources ? nullptr : &resources;
}
int kpi_OSKextLoadKextWithIdentifier(const char *id) {
    loaded = id;
    return static_cast<int>(kext_error);
}
uint32_t kpi_OSMetaClass_getClassSize(const OSMetaClass *m) {
    CHECK(m == &kpi_gMetaClass_IOAccelerator);
    return class_size;
}
void *kpi_OSMetaClass_preModLoad(const char *) {
    return &pre_handle;
}
int kpi_OSMetaClass_postModLoad(void *h) {
    CHECK(h == &pre_handle);
    return 0;
}
void kpi_OSMetaClass_ctor(OSMetaClass *, const char *name, const OSMetaClass *super, unsigned size) {
    CHECK(!std::strcmp(name, "MalumRock3aAccelerator") && super == &kpi_gMetaClass_IOAccelerator &&
          size == 0x400);
}
void kpi_OSMetaClass_instanceConstructed(const OSMetaClass *m) {
    constructed_meta = m;
}
void kpi_IOAccelerator_ctor(void *self, const OSMetaClass *) {
    instance = static_cast<IOService *>(self);
}
bool kpi_IOService_init(IOService *s, OSDictionary *) {
    return s == instance;
}
void kpi_IORegistryEntry_setName(void *s, const char *n, const IORegistryPlane *) {
    CHECK(s == instance);
    strings["name"] = n;
}
bool kpi_IORegistryEntry_setPropStr(void *s, const char *k, const char *v) {
    CHECK(s == instance);
    strings[k] = v;
    return true;
}
bool kpi_IORegistryEntry_setPropU64(void *s, const char *k, uint64_t v, unsigned bits) {
    CHECK(s == instance && bits == 32);
    numbers[k] = v;
    return true;
}
bool kpi_IOService_attach(IOService *s, IOService *p) {
    CHECK(s == instance && p == &resources);
    ++attached;
    return true;
}
bool kpi_IOService_start(IOService *s, IOService *p) {
    CHECK(s == instance && p == &resources);
    return start_ok;
}
void kpi_IOService_detach(IOService *s, IOService *p) {
    CHECK(s == instance && p == &resources);
    ++detached;
}
void kpi_IOService_registerService(IOService *s, IOOptionBits) {
    CHECK(s == instance);
    ++registered;
}
}
namespace {
using GetMeta = const OSMetaClass *(*)(const void *) noexcept;
void refused(const char *reason) {
    CHECK(!ravyn::display::rock3a::accel::publish());
    CHECK(!registered && log_text.find(reason) != std::string::npos);
    CHECK(!ravyn::display::rock3a::accel::publish()); // never retried
}
} // namespace
int main(int argc, char **argv) {
    CHECK(argc == 2);
    const std::string mode = argv[1];
    if (mode == "publish") {
        CHECK(ravyn::display::rock3a::accel::publish());
        CHECK(loaded == "com.apple.iokit.IOGraphicsFamily");
        CHECK(attached == 1 && registered == 1 && !detached);
        CHECK(strings["name"] == "MalumRock3aAccelerator" && strings["IOClass"] == "MalumRock3aAccelerator");
        CHECK(strings["IOMatchCategory"] == "IOAccelerator");
        CHECK(strings["MetalPluginName"] == "MalumRock3aMetal");
        CHECK(strings["MetalPluginClassName"] == "MalumRock3aMTLDevice");
        CHECK(strings["MalumRenderer"] == ravyn::display::rock3a::accel::kRenderer);
        CHECK(numbers["IOAccelRevision"] == 2 && numbers["IOAcceleratorTypes"] == 1);
        CHECK(!strings.count("IOUserClientClass")); // registry-only: no way to open it
        // Inherited IOAccelerator slots survive; only destructor and class identity are replaced.
        CHECK(instance->methods[kpi::kSlotDtorD1] != 0x1111 && instance->methods[kpi::kSlotDtorD0] != 0x2222);
        CHECK(instance->methods[2] == 0x3333);
        auto get = reinterpret_cast<GetMeta>(instance->methods[kpi::kSlotGetMetaClass]);
        CHECK(get(instance) == constructed_meta && constructed_meta);
        CHECK(log_text.find("registered") != std::string::npos);
        CHECK(!ravyn::display::rock3a::accel::publish() && registered == 1);
    } else if (mode == "no-resources") {
        no_resources = true;
        refused("IOResources missing");
    } else if (mode == "no-family") {
        kext_error = 5;
        refused("IOAccelerator class unavailable");
    } else if (mode == "too-large") {
        class_size = 0x401;
        refused("larger than reserved");
    } else if (mode == "start-fails") {
        start_ok = false;
        refused("start failed");
        CHECK(attached == 1 && detached == 1);
    } else {
        return 2;
    }
    std::printf("PASS accel %s\n", mode.c_str());
}
