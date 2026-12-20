// Exercise the real attach sequence against a small IOKit model, without target MMIO.
#include "vma2_kpi.hpp"
#include "rock3a/display_rk3568.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>

#define CHECK(x) do { if (!(x)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #x); std::abort(); } } while (0)
namespace ravyn {
struct OSMetaClass { uint64_t methods; };
struct IOService {
    uint64_t *methods;
    IOService *parent;
    bool started, held;
};
struct OSDictionary {};
}
using namespace ravyn;
namespace {
enum class Fail { Load, Existing, Geometry, Properties, Attach, Probe, Start, None };
Fail fault;
uint64_t methods[kpi::kVtableSlotsIOService]{};
IOService resources{}, provider{}, fb{};
OSDictionary match;
bool published, matching, marked;
bool start(IOService *s, IOService *p) {
    CHECK(s->parent == p && !s->started);
    if (s == &fb && fault == Fail::Start) return false;
    return s->started = true;
}
void stop(IOService *s, IOService *p) {
    CHECK(s->started && s->parent == p);
    s->started = false;
}
}
extern "C" {
extern const OSMetaClass kpi_gMetaClass_IOService{1};
extern const OSMetaClass kpi_gMetaClass_IOBootFramebuffer{1};
void ravyn_darwin_iolog_tramp(const char *, const uint64_t *, size_t) {}
void ravyn_mlog_klog(const char *, const uint64_t *, size_t) {}
IOService *kpi_IOService_getResourceService() { return &resources; }
IOService *kpi_IOService_getPlatform() { return &resources; }
int kpi_OSKextLoadKextWithIdentifier(const char *id) {
    CHECK(!std::strcmp(id, "com.apple.iokit.IOGraphicsFamily"));
    return fault == Fail::Load;
}
OSDictionary *kpi_IOService_serviceMatching(const char *name, OSDictionary *) {
    CHECK(!std::strcmp(name, "IOBootFramebuffer"));
    matching = true;
    return &match;
}
IOService *kpi_IOService_copyMatchingService(OSDictionary *) {
    if (fault != Fail::Existing) return nullptr;
    fb.held = true;
    return &fb;
}
IOReturn kpi_IOPlatformExpert_getConsoleInfo(IOService *, PE_Video *v) {
    v->v_baseAddr = 0xef800000;
    v->v_width = 1920;
    v->v_height = 1080;
    v->v_rowBytes = fault == Fail::Geometry ? 4096 : 7680;
    v->v_depth = 32;
    return kIOReturnSuccess;
}
IOService *kpi_IOService_alloc(const OSMetaClass *) {
    CHECK(!provider.held && fault != Fail::Existing && fault != Fail::Geometry);
    provider = {methods, nullptr, false, true};
    return &provider;
}
IOService *kpi_IOBootFramebuffer_alloc(const OSMetaClass *) {
    CHECK(!fb.held && provider.started && marked);
    fb = {methods, nullptr, false, true};
    return &fb;
}
bool kpi_IOService_init(IOService *s, OSDictionary *) { return s->held; }
void kpi_IORegistryEntry_setName(void *, const char *, const IORegistryPlane *) {}
bool kpi_IORegistryEntry_setPropStr(void *, const char *, const char *) { return fault != Fail::Properties; }
bool kpi_IORegistryEntry_setPropU64(void *, const char *key, uint64_t value, unsigned int bits) {
    CHECK(bits == 32);
    if (!std::strcmp(key, "AAPL,boot-display")) marked = value == 1;
    return true;
}
bool kpi_IOService_attach(IOService *s, IOService *p) {
    CHECK(!s->parent && p == (s == &fb ? &provider : &resources));
    if (s == &fb && fault == Fail::Attach) return false;
    s->parent = p;
    return true;
}
void kpi_IOService_detach(IOService *s, IOService *p) {
    CHECK(s->parent == p && !s->started);
    s->parent = nullptr;
}
void kpi_OSObject_release(const OSObject *o) {
    if (o == reinterpret_cast<const OSObject *>(&match)) {
        CHECK(matching);
        matching = false;
        return;
    }
    auto *s = reinterpret_cast<IOService *>(const_cast<OSObject *>(o));
    CHECK((s == &provider || s == &fb) && s->held && !s->parent && !s->started);
    s->held = false;
}
IOService *kpi_IOBootFramebuffer_probe(IOService *s, IOService *p, int32_t *) {
    CHECK(s == &fb && s->parent == p && p->started && !published);
    return fault == Fail::Probe ? nullptr : s;
}
void kpi_IOService_registerService(IOService *s, IOOptionBits) {
    CHECK(s == &provider && fb.started && !published);
    published = true;
}
uint64_t kpi_IORegistryEntry_getRegistryEntryID(void *s) { CHECK(s == &fb); return 42; }
}
int main() {
    methods[kpi::kSlotStart] = reinterpret_cast<uint64_t>(start);
    methods[kpi::kSlotStop] = reinterpret_cast<uint64_t>(stop);
    constexpr Fail cases[] = {Fail::Load, Fail::Existing, Fail::Geometry, Fail::Properties, Fail::Attach,
                              Fail::Probe, Fail::Start, Fail::None};
    for (auto item : cases) {
        fault = item;
        marked = false;
        display::rock3a::publish_boot_display();
        CHECK(!matching && published == (item == Fail::None));
        CHECK(provider.held == published && fb.held == published);
    }
    display::rock3a::publish_boot_display(); // no second provider
}
