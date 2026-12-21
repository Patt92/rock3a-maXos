// Publish the real ROCK 3A IOMobileFramebuffer through modeled IOKit KPIs and drive its user
// client through the installed vtable slots. One process per case: publish() allows one attempt.
#include "rock3a/present_service_rk3568.hpp"
#include "display_modes.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>
using namespace ravyn;
using namespace ravyn::display;
using namespace ravyn::display::rock3a;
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
struct OSObject {
    uint8_t raw[0x20]; // IOAV element fields poked at +0x10/+0x18
    int refs, holders;
    bool singleton;
    std::string text;
    uint64_t number;
    std::map<std::string, OSObject *> dict;
    std::vector<OSObject *> array;
};
struct IOLock {
    bool held;
};
} // namespace ravyn
namespace {
IOService provider{};
IOService *node;
std::vector<OSObject *> objects;
OSObject yes{{}, 1, 0, true, {}, 1, {}, {}}, no{{}, 1, 0, true, {}, 0, {}, {}};
std::map<std::string, std::string> strs;
std::map<std::string, uint64_t> nums;
std::map<std::string, OSObject *> props;
std::string node_name, log_text;
unsigned registered, detached, restored, submitted, task_refs, ports_released, async_refs, rejected_submit,
    locks_live, class_size = 0x23a0; // 26C62's IOMobileFramebufferLegacy
uint32_t uid = 88;
int kext_error, ws_task, ws_other, finder;
bool start_ok = true, close_during_submit, av_family = true;
task_t current = &ws_task;
const char *process = "WindowServer";
modes::AvTiming timing{};
bool preferred;
void base_destroy(void *) {}
OSObject *make() {
    auto *o = new OSObject{};
    o->refs = 1;
    objects.push_back(o);
    return o;
}
void hold(const OSObject *o) {
    auto *m = const_cast<OSObject *>(o);
    if (m->singleton) return;
    ++m->refs;
    ++m->holders;
}

using Open = IOReturn (*)(void *, task_t, void *, uint32_t, IOUserClient **) noexcept;
using Close = IOReturn (*)(void *) noexcept;
using Call = IOReturn (*)(void *, uint32_t, IOExternalMethodArguments *, IOExternalMethodDispatch *,
                          OSObject *, void *) noexcept;
using Destroy = void (*)(void *) noexcept;
using Port = IOReturn (*)(void *, void *, uint32_t, uint32_t) noexcept;
template <class F> F slot(void *object, unsigned i) {
    return reinterpret_cast<F>((*reinterpret_cast<uint64_t **>(object))[i]);
}
IOUserClient *active;
IOUserClient *open(task_t task) {
    current = static_cast<task_t>(task);
    IOUserClient *client = nullptr;
    CHECK(slot<Open>(node, kpi::kSlotNewUserClient4)(node, task, nullptr, 0, &client) == kIOReturnSuccess);
    return client;
}
IOReturn call(IOUserClient *c, unsigned selector, IOExternalMethodArguments &a) {
    return slot<Call>(c, kpi::kSlotUCExternalMethod)(c, selector, &a, nullptr, nullptr, nullptr);
}
uint64_t out[4];
IOExternalMethodArguments outputs(uint32_t n) {
    IOExternalMethodArguments a{};
    a.scalarOutput = out;
    a.scalarOutputCount = n;
    return a;
}
IOReturn query(IOUserClient *c, unsigned selector, uint32_t n = 1) {
    auto a = outputs(n);
    return call(c, selector, a);
}
IOReturn with_inputs(IOUserClient *c, unsigned selector, std::initializer_list<uint64_t> values, uint32_t n = 1) {
    static uint64_t in[4];
    unsigned i = 0;
    for (auto v : values)
        in[i++] = v;
    auto a = outputs(n);
    a.scalarInput = in;
    a.scalarInputCount = i;
    return call(c, selector, a);
}
uint32_t record[present::record_bytes / 4];
IOReturn swap(IOUserClient *c, uint32_t ticket, uint32_t desktop, uint32_t updates = 1) {
    std::memset(record, 0, sizeof record);
    record[0x98 / 4] = ticket;
    record[0x9c / 4] = desktop;
    record[0x14c / 4] = updates;
    IOExternalMethodArguments a{};
    a.structureInput = record;
    a.structureInputSize = sizeof record;
    return call(c, 5, a);
}
} // namespace

namespace ravyn::display::rock3a::present {
bool linked() noexcept {
    return true;
}
bool restore_console() noexcept {
    ++restored;
    return true;
}
IOReturn submit(task_t t, const Request &r) noexcept {
    CHECK(t == &ws_task && t == current && r.desktop == 73 && !r.cursor_changed);
    ++submitted;
    if (close_during_submit) {
        // IOKit may close the connection from another thread while the frame is being copied.
        const auto before = restored;
        CHECK(slot<Close>(active, kpi::kSlotUCClientClose)(active) == kIOReturnSuccess && restored == before);
    }
    return rejected_submit ? kIOReturnIOError : kIOReturnSuccess;
}
bool publish_client(IOService *) noexcept {
    std::abort();
}
} // namespace ravyn::display::rock3a::present

extern "C" {
extern const OSMetaClass kpi_gMetaClass_IOUserClient{1}, kpi_gMetaClass_IOMobileFramebufferLegacy{2},
    kpi_gMetaClass_IOAVVideoTimingElement{3}, kpi_gMetaClass_IOAVVideoColorElement{4};
extern const uint64_t kpi_vtable_OSMetaClass[kpi::kVtableSlotsOSMetaClass + 2]{};
extern const uint64_t kpi_vtable_IOUserClient[kpi::kVtableSlotsIOUserClient + 2]{
    0, 0, reinterpret_cast<uint64_t>(base_destroy)};
extern const uint64_t kpi_vtable_IOMobileFramebufferLegacy[kpi::kVtableSlotsIOMobileFramebufferLegacy + 2]{};
void *kpi_IOMallocData(size_t n) {
    return std::malloc(n);
}
void kpi_IOFreeData(void *p, size_t) {
    std::free(p);
}
void ravyn_darwin_iolog_tramp(const char *, const uint64_t *, size_t) {}
void ravyn_mlog_klog(const char *fmt, const uint64_t *, size_t) {
    log_text += fmt;
}
IOLock *kpi_IOLockAlloc() {
    ++locks_live;
    return new IOLock{};
}
void kpi_IOLockFree(IOLock *l) {
    CHECK(!l->held && locks_live);
    --locks_live;
    delete l;
}
void kpi_IOLockLock(IOLock *l) {
    CHECK(!l->held);
    l->held = true;
}
void kpi_IOLockUnlock(IOLock *l) {
    CHECK(l->held);
    l->held = false;
}
void kpi_proc_selfname(char *buf, int n) {
    std::snprintf(buf, n, "%s", process);
}
uint32_t kpi_kauth_getuid() {
    return uid;
}
task_t kpi_current_task() {
    return current;
}
void kpi_task_reference(task_t) {
    ++task_refs;
}
void kpi_task_deallocate(task_t) {
    CHECK(task_refs);
    --task_refs;
}
uint64_t kpi_mach_absolute_time() {
    return 0x1234;
}
void kpi_ipc_port_release_send(void *) {
    ++ports_released;
}
void kpi_IOUserClient_setAsyncReference64(uint64_t *ref, void *port, uint64_t cb, uint64_t, task_t task) {
    CHECK(ref && port && cb == 0xc0de && task == &ws_task);
    ++async_refs;
}
int kpi_OSKextLoadKextWithIdentifier(const char *id) {
    if (!std::strcmp(id, "com.apple.iokit.IOAVFamily")) return av_family ? 0 : 5;
    CHECK(!std::strcmp(id, "com.apple.iokit.IOMobileGraphicsFamily"));
    return kext_error;
}
uint32_t kpi_OSMetaClass_getClassSize(const OSMetaClass *m) {
    return m == &kpi_gMetaClass_IOUserClient ? 0x200 : class_size;
}
void *kpi_OSMetaClass_preModLoad(const char *id) {
    CHECK(!std::strcmp(id, "com.apple.driver.FairPlayIOKit"));
    return &provider;
}
int kpi_OSMetaClass_postModLoad(void *) {
    return 0;
}
void kpi_OSMetaClass_ctor(OSMetaClass *, const char *name, const OSMetaClass *super, unsigned size) {
    const std::string n = name;
    if (n == "AppleCLCD2")
        CHECK(super == &kpi_gMetaClass_IOMobileFramebufferLegacy && size == 0x2800);
    else if (n == "MalumRock3aMobileFramebuffer")
        CHECK(super && super != &kpi_gMetaClass_IOMobileFramebufferLegacy && size == 0x2800);
    else
        CHECK(n.rfind("IOMobileFramebuffer", 0) == 0 && super == &kpi_gMetaClass_IOUserClient);
}
void kpi_OSMetaClass_instanceConstructed(const OSMetaClass *) {}
void kpi_IOMobileFramebufferLegacy_ctor(void *self, const OSMetaClass *) {
    node = static_cast<IOService *>(self);
}
void kpi_IOUserClient_ctor(void *, const OSMetaClass *) {}
bool kpi_IOUserClient_initWithTask4(void *, task_t, void *, uint32_t, OSDictionary *) {
    return true;
}
bool kpi_IOService_init(IOService *, OSDictionary *) {
    return true;
}
void kpi_IORegistryEntry_setName(void *s, const char *n, const IORegistryPlane *) {
    if (s == node) node_name = n;
}
bool kpi_IORegistryEntry_setPropStr(void *s, const char *k, const char *v) {
    CHECK(s == node);
    strs[k] = v;
    return true;
}
bool kpi_IORegistryEntry_setPropU64(void *s, const char *k, uint64_t v, unsigned) {
    CHECK(s == node);
    nums[k] = v;
    return true;
}
bool kpi_IORegistryEntry_setPropBool(void *s, const char *k, bool v) {
    CHECK(s == node);
    nums[k] = v;
    return true;
}
bool kpi_IORegistryEntry_setPropObj(void *s, const char *k, OSObject *v) {
    CHECK(s == node && v && !props.count(k));
    hold(v);
    props[k] = v;
    return true;
}
uint64_t kpi_IORegistryEntry_getRegistryEntryID(void *) {
    return 0x100000abcULL; // the low 32 bits are the display ID
}
OSObject *kpi_OSDictionary_withCapacity(unsigned) {
    return make();
}
OSObject *kpi_OSArray_withCapacity(unsigned) {
    return make();
}
bool kpi_OSDictionary_setObject(OSObject *d, const char *k, const OSObject *v) {
    CHECK(d && v && !d->dict.count(k));
    hold(v);
    d->dict[k] = const_cast<OSObject *>(v);
    return true;
}
bool kpi_OSArray_setObject(OSObject *a, const OSObject *v) {
    hold(v);
    a->array.push_back(const_cast<OSObject *>(v));
    return true;
}
OSObject *kpi_OSString_withCString(const char *s) {
    auto *o = make();
    o->text = s;
    return o;
}
OSObject *kpi_OSNumber_withNumber(uint64_t v, uint32_t) {
    auto *o = make();
    o->number = v;
    return o;
}
OSObject *kpi_OSBoolean_withBoolean(bool v) {
    return v ? &yes : &no;
}
void kpi_OSObject_release(const OSObject *o) {
    auto *m = const_cast<OSObject *>(o);
    CHECK(!m->singleton && m->refs > 0);
    --m->refs;
}
OSObject *kpi_IOAVVideoColorElement_withCapabilities(uint32_t type, uint32_t depth, uint32_t, uint32_t, uint32_t,
                                                     uint32_t colorimetry, bool, const OSDictionary *,
                                                     const OSDictionary *, const OSDictionary *, const void *) {
    CHECK(type == 2 && depth == 8 && colorimetry == 10);
    return make();
}
OSObject *kpi_IOAVVideoTimingElement_withData(const void *data, uint32_t, uint32_t) {
    std::memcpy(&timing, data, sizeof timing);
    return make();
}
void kpi_IOAVVideoTimingElement_setIsPreferred(OSObject *, bool p) {
    preferred = p;
}
void kpi_IOAVVideoTimingElement_setColorElements(OSObject *t, OSObject *colors) {
    hold(colors);
    t->dict["colors"] = colors;
}
bool kpi_IOService_attach(IOService *s, IOService *p) {
    if (s == node) CHECK(p == &provider);
    return true;
}
bool kpi_IOService_start(IOService *s, IOService *) {
    return s == node ? start_ok : true;
}
void kpi_IOService_detach(IOService *s, IOService *p) {
    CHECK(s == node && p == &provider);
    ++detached;
}
void kpi_IOService_registerService(IOService *s, IOOptionBits) {
    CHECK(s == node);
    ++registered;
}
bool kpi_IOService_terminate(IOService *, IOOptionBits) {
    return true;
}
}

namespace {
// Every reference is owned by exactly the containers that retained it: no leak, no over-release.
void check_references() {
    for (auto *o : objects)
        CHECK(o->refs == o->holders);
}

void published() {
    CHECK(mfb::publish(&provider) && registered == 1 && !mfb::publish(&provider));
    CHECK(node_name == "MalumRock3aMobileFramebuffer" && strs["IOClass"] == node_name);
    CHECK(strs["IOUserClientClass"].rfind("IOMobileFramebuffer", 0) == 0 && strs["IOName"] == "display0");
    CHECK(strs["IOMFBUUID"].size() == 36 && strs["IOMFBUUID"] == strs["DisplayContainerID"]);
    CHECK(nums["DisplayWidth"] == 1920 && nums["DisplayHeight"] == 1080 && nums["canvas-width"] == 1920);
    CHECK(nums["DPTimingModeId"] == modes::kTimingIdBase && nums["DPColorModeId"] == modes::kColorIdBase);
    CHECK(nums["CursorPlane"] == cursor::layer && nums["external"] == 1 && nums["primary"] == 0);
    CHECK(nums["DisplayID"] == 0xabc && nums["DisplayCount"] == 1);
    auto *base = reinterpret_cast<uint8_t *>(node);
    CHECK(*reinterpret_cast<uint32_t *>(base + MALUM_MFB_CACHED_SIZE) == 1920 &&
          *reinterpret_cast<uint32_t *>(base + MALUM_MFB_CACHED_SIZE + 4) == 1080);
    CHECK(props["IOMFBNumLayers"]->dict["MaxNumLayers"]->number == 2);
    CHECK(props["IOMFBScalingLimits"]->dict["RGBLayer_MinScaleFraction"]->number == 1);
    CHECK(props["IOMFBMaxSrcPixels"]->dict["MaxSrcBufferWidth"]->number == 1920);
    CHECK(props["DisplayAttributes"]->dict["ProductAttributes"]->dict["ProductName"]->text == "HDMI Display");
    CHECK(props["Transport"]->dict["Upstream"]->text == "HDMI");
    // CEA 1080p60 as programmed by display_rk3568: 2200x1125 total at 148.5 MHz, positive syncs.
    CHECK(timing.h.total == 2200 && timing.h.active == 1920 && timing.h.front_porch == 88 &&
          timing.h.sync_width == 44 && timing.h.back_porch == 148 && timing.h.sync_polarity == 1);
    CHECK(timing.v.total == 1125 && timing.v.active == 1080 && timing.v.front_porch == 2 &&
          timing.v.sync_width == 5 && timing.v.back_porch == 38 && timing.v.sync_polarity == 1);
    CHECK(timing.tail[0] == 148500000 && preferred);
    auto *element = props["TimingElements"]->array.at(0);
    CHECK(element == props["PreferredTimingElements"]->array.at(0));
    CHECK(*reinterpret_cast<uint64_t *>(element->raw + 0x10) == modes::kTimingIdBase);
    CHECK(element->dict["colors"] == props["ColorElements"]);
    check_references();

    using U32 = uint32_t (*)(const void *) noexcept;
    using Size = void (*)(const void *, uint32_t *, uint32_t *) noexcept;
    CHECK(slot<U32>(node, kpi::kSlotMfbDisplayWidth)(node) == 1920);
    CHECK(slot<U32>(node, kpi::kSlotMfbDisplayHeight)(node) == 1080);
    CHECK(slot<U32>(node, kpi::kSlotMfbGetFramebufferId)(node) == 0xabc);
    uint32_t w = 0, h = 0;
    slot<Size>(node, kpi::kSlotMfbGetDisplaySize)(node, &w, &h);
    CHECK(w == 1920 && h == 1080);
}

void clients() {
    published();
    // Any process may read the display description.
    uid = 501;
    process = "Finder";
    auto *reader = open(&finder);
    CHECK(query(reader, 8, 2) == 0 && out[0] == 1920 && out[1] == 1080);
    CHECK(query(reader, 7) == 0 && out[0] == 0xabc);
    CHECK(query(reader, 25) == 0 && out[0] == 1 && query(reader, 18) == 0 && out[0] == 1);
    CHECK(query(reader, 28) == 0 && out[0] == (96u << 16) && query(reader, 90) == 0 && out[0] == 0x42c00000);
    CHECK(query(reader, 77) == 0 && out[0] == 0x1234 && query(reader, 999) == kIOReturnUnsupported);
    CHECK(with_inputs(reader, 23, {modes::kColorIdBase, modes::kTimingIdBase}) == 0);
    CHECK(with_inputs(reader, 23, {modes::kColorIdBase, modes::kTimingIdBase + 1}) == kIOReturnBadArgument);
    CHECK(with_inputs(reader, 53, {3840, 2160}) == 0 && log_text.find("canvas") != std::string::npos);
    uint32_t block[11]{};
    auto get = outputs(0);
    uint64_t type = 0x41;
    get.scalarInput = &type;
    get.scalarInputCount = 1;
    get.structureOutput = block;
    get.structureOutputSize = sizeof block;
    CHECK(call(reader, 79, get) == 0 && block[0] == modes::kColorIdBase && block[1] == modes::kTimingIdBase);
    uint8_t gamma[0xc0c];
    std::memset(gamma, 0x5a, sizeof gamma);
    IOExternalMethodArguments g{};
    g.structureInput = gamma;
    g.structureInputSize = sizeof gamma;
    CHECK(call(reader, 17, g) == 0);
    std::memset(gamma, 0, sizeof gamma);
    g = {};
    g.structureOutput = gamma;
    g.structureOutputSize = sizeof gamma;
    CHECK(call(reader, 27, g) == 0 && gamma[0xc0b] == 0x5a);
    CHECK(query(reader, 4) == kIOReturnNotPrivileged && swap(reader, 1, 73) == kIOReturnNotPrivileged);
    CHECK(log_text.find("swap refused") != std::string::npos);
    CHECK(query(reader, 123, 4) == 0 && out[0] == 1920 && out[3] == 1);

    // WindowServer becomes the single swap owner.
    uid = 88;
    process = "WindowServer";
    auto *ws = open(&ws_task);
    auto *second = open(&ws_other);
    CHECK(query(second, 4) == 0 && out[0] == 1); // the first SwapBegin wins
    current = &ws_task;
    CHECK(query(ws, 4) == kIOReturnExclusiveAccess);
    current = &ws_other;
    CHECK(slot<Close>(second, kpi::kSlotUCClientClose)(second) == 0 && restored == 1);
    CHECK(query(second, 8, 2) == kIOReturnNotOpen);
    slot<Destroy>(second, kpi::kSlotDtorD0)(second);

    current = &ws_task;
    CHECK(query(ws, 4) == 0 && out[0] == 1 && query(ws, 4) == kIOReturnBusy);
    CHECK(swap(ws, 2, 73) == kIOReturnNotReady && !submitted);
    CHECK(swap(ws, 1, 73) == 0 && submitted == 1);
    CHECK(with_inputs(ws, 83, {0}) == 0 && out[0] == 73 && with_inputs(ws, 83, {1}) == 0 && out[0] == 0);
    CHECK(with_inputs(ws, 6, {1, 0}) == 0 && query(ws, 91) == 0 && out[0] == 1);
    // Outside the supported subset (layer 2): ticket completes, nothing is drawn, the log says why.
    CHECK(query(ws, 4) == 0 && out[0] == 2);
    CHECK(swap(ws, 2, 73, 1u | 4u) == 0 && submitted == 1 && log_text.find("swap not shown") != std::string::npos);
    CHECK(with_inputs(ws, 6, {2, 0}) == 0);
    // A failed hardware submit also completes the ticket.
    CHECK(query(ws, 4) == 0 && out[0] == 3);
    rejected_submit = 1;
    CHECK(swap(ws, 3, 73) == 0 && submitted == 2 && with_inputs(ws, 6, {3, 0}) == 0);
    rejected_submit = 0;
    CHECK(with_inputs(ws, 83, {0}) == 0 && out[0] == 73);
    current = &finder;
    CHECK(query(ws, 4) == kIOReturnNotPrivileged); // the owner's connection used from another task

    // Notification port and the hot-plug callout.
    current = &ws_task;
    int port = 0, replacement = 0;
    auto reg = slot<Port>(ws, kpi::kSlotUCRegisterNotificationPort);
    CHECK(with_inputs(ws, 72, {0xc0de, 7, 0}) == kIOReturnNotReady); // no port yet
    CHECK(reg(ws, &port, 0, 0) == 0 && with_inputs(ws, 72, {0xc0de, 7, 0}) == 0 && async_refs == 1);
    CHECK(reg(ws, &replacement, 0, 0) == 0 && ports_released == 1);
    CHECK(reg(ws, &port, 12, 0) != 0);
    CHECK(slot<Close>(ws, kpi::kSlotUCClientClose)(ws) == 0 && ports_released == 2 && restored == 2);
    CHECK(slot<Close>(ws, kpi::kSlotUCClientClose)(ws) == kIOReturnNotOpen && reg(ws, &port, 0, 0) != 0);
    CHECK(swap(ws, 4, 73) == kIOReturnNotOpen);
    slot<Destroy>(ws, kpi::kSlotDtorD0)(ws);
    CHECK(restored == 2);

    // The display is free again for the next WindowServer.
    auto *next = open(&ws_task);
    CHECK(query(next, 4) == 0 && out[0] == 1 && swap(next, 1, 73) == 0 && submitted == 3);
    slot<Destroy>(next, kpi::kSlotDtorD0)(next); // destroyed without close (crashed client)
    CHECK(restored == 3);
    // Closed while its frame is in submit: the display is returned once the submit has finished.
    active = open(&ws_task);
    CHECK(query(active, 4) == 0 && out[0] == 1);
    close_during_submit = true;
    CHECK(swap(active, 1, 73) == 0 && submitted == 4 && restored == 4);
    close_during_submit = false;
    slot<Destroy>(active, kpi::kSlotDtorD0)(active);
    CHECK(restored == 4);
    // WindowServer's main and CoreAnimation clients both swap (26B131 opens two); other tasks may not.
    auto *main_client = open(&ws_task);
    auto *ca = open(&ws_task);
    CHECK(query(main_client, 4) == 0 && out[0] == 1 && query(ca, 4) == 0 && out[0] == 1);
    CHECK(swap(main_client, 1, 73) == 0 && swap(ca, 1, 73) == 0 && submitted == 6);
    auto *other = open(&ws_other);
    CHECK(query(other, 4) == kIOReturnExclusiveAccess && swap(other, 1, 73) == kIOReturnNotPrivileged);
    current = &ws_task;
    slot<Destroy>(main_client, kpi::kSlotDtorD0)(main_client); // not the last to begin: display stays
    CHECK(restored == 4 && query(ca, 4) == 0 && out[0] == 2 && swap(ca, 2, 73) == 0 && submitted == 7);
    slot<Destroy>(ca, kpi::kSlotDtorD0)(ca);
    CHECK(restored == 5);
    current = &ws_other;
    CHECK(query(other, 4) == 0 && out[0] == 1); // the display is free for the next task
    slot<Destroy>(other, kpi::kSlotDtorD0)(other);
    CHECK(restored == 6);
    current = &finder;
    slot<Destroy>(reader, kpi::kSlotDtorD0)(reader);
    CHECK(!task_refs && restored == 6 && locks_live == 2); // only the shared and frame locks remain
    check_references();
}

void failure(const char *why) {
    CHECK(!mfb::publish(&provider) && !registered && log_text.find(why) != std::string::npos);
    CHECK(!mfb::publish(&provider)); // a second attempt never redefines the classes
}
} // namespace

int main(int argc, char **argv) {
    const std::string mode = argc > 1 ? argv[1] : "";
    if (mode == "clients") {
        clients();
    } else if (mode == "no-ioav") {
        av_family = false;
        CHECK(mfb::publish(&provider) && !props.count("TimingElements") && log_text.find("IOAVFamily") != std::string::npos);
        check_references();
    } else if (mode == "no-family") {
        kext_error = 5;
        failure("unavailable");
    } else if (mode == "too-large") {
        class_size = 0x2801;
        failure("unavailable");
    } else if (mode == "start-fails") {
        start_ok = false;
        failure("start failed");
        CHECK(detached == 1);
    } else {
        return 2;
    }
    std::puts("ok");
}
