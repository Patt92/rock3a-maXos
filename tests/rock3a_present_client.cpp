// Exercise the real type-0 user client through the published slots. Only IOKit
// allocation, credentials and the hardware submit/restore boundary are modeled.
#include "rock3a/present_service_rk3568.hpp"
#include "tools/rock3a-present.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
using namespace ravyn;
using namespace ravyn::display::rock3a::present;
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
IOService provider{}, node{};
unsigned references, restored, submitted, uid = 88;
bool reject, reported, close_during_submit, program;
unsigned step;
static uint32_t base_image[R3_WIDTH * R3_HEIGHT], mouse_image[R3_CURSOR * R3_CURSOR];
static uint32_t frames[2][R3_WIDTH * R3_HEIGHT];
static Composer composer{};
int task, other;
task_t current = &task;
const char *process_name = "WindowServer";
void base_destroy(void *) {}
using Open = IOReturn (*)(void *, task_t, void *, uint32_t, IOUserClient **) noexcept;
using Close = IOReturn (*)(void *) noexcept;
using Call = IOReturn (*)(void *, uint32_t, IOExternalMethodArguments *, IOExternalMethodDispatch *,
                          OSObject *, void *) noexcept;
using Destroy = void (*)(void *) noexcept;
IOUserClient *client;
template <class F> F method(unsigned i) {
    return reinterpret_cast<F>((*reinterpret_cast<uint64_t **>(client))[i]);
}
IOReturn call(unsigned selector, IOExternalMethodArguments &arg) {
    return method<Call>(kpi::kSlotUCExternalMethod)(client, selector, &arg, nullptr, nullptr, nullptr);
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
    if (program) {
        CHECK(t == &task && r.ticket == step + 1);
        CHECK(r.desktop == (step < R3_STEPS && step % 3 == 0 ? 73u : 0u));
        CHECK(r.cursor_changed && r.pointer.surface == (step == R3_STEPS ? 0u : 82u));
        scanout::Image base{reinterpret_cast<uint8_t *>(base_image), R3_WIDTH, R3_HEIGHT, R3_WIDTH * 4,
                            sizeof base_image};
        scanout::Image mouse{reinterpret_cast<uint8_t *>(mouse_image), R3_CURSOR, R3_CURSOR, R3_CURSOR * 4,
                             sizeof mouse_image};
        auto *back = frames[step % 2];
        CHECK(composer.compose(r, base, bgra, mouse, step ? frames[(step - 1) % 2] : nullptr, back));
        if (step < R3_STEPS) CHECK(back[800 * R3_WIDTH + 260 + 40 * step] == 0xffff932e);
        if (step) CHECK(back[800 * R3_WIDTH + 260 + 40 * (step - 1)] == 0xff08182d);
        if (step == R3_STEPS) CHECK(!std::memcmp(back, base_image, sizeof base_image));
        return kIOReturnSuccess;
    }
    CHECK(t == &task && r.desktop == 73);
    ++submitted;
    if (close_during_submit) {
        CHECK(method<Close>(kpi::kSlotUCClientClose)(client) == kIOReturnSuccess);
        CHECK(!restored);
    }
    return reject ? kIOReturnIOError : kIOReturnSuccess;
}
} // namespace ravyn::display::rock3a::present
extern "C" {
extern const OSMetaClass kpi_gMetaClass_IOService{1}, kpi_gMetaClass_IOUserClient{1};
extern const uint64_t kpi_vtable_OSMetaClass[kpi::kVtableSlotsOSMetaClass + 2]{};
extern const uint64_t kpi_vtable_IOUserClient[kpi::kVtableSlotsIOUserClient + 2]{
    0, 0, reinterpret_cast<uint64_t>(base_destroy)};
extern const uint64_t kpi_vtable_IOService[kpi::kVtableSlotsIOService + 2]{};
void *kpi_IOMallocData(size_t n) {
    return std::malloc(n);
}
void kpi_IOFreeData(void *p, size_t) {
    std::free(p);
}
void ravyn_darwin_iolog_tramp(const char *, const uint64_t *, size_t) {}
void ravyn_mlog_klog(const char *, const uint64_t *, size_t) {}
void kpi_proc_selfname(char *buf, int n) {
    std::snprintf(buf, n, "%s", process_name);
}
uint32_t kpi_kauth_getuid() {
    return uid;
}
task_t kpi_current_task() {
    return current;
}
void kpi_task_reference(task_t t) {
    CHECK(t == &task);
    ++references;
}
void kpi_task_deallocate(task_t t) {
    CHECK(t == &task && references);
    --references;
}
uint32_t kpi_OSMetaClass_getClassSize(const OSMetaClass *) {
    return 0x200;
}
void *kpi_OSMetaClass_preModLoad(const char *) {
    return &provider;
}
int kpi_OSMetaClass_postModLoad(void *) {
    return 0;
}
void kpi_OSMetaClass_ctor(OSMetaClass *, const char *, const OSMetaClass *, unsigned) {}
void kpi_OSMetaClass_instanceConstructed(const OSMetaClass *) {}
void kpi_IOUserClient_ctor(void *, const OSMetaClass *) {}
bool kpi_IOUserClient_initWithTask4(void *, task_t t, void *, uint32_t type, OSDictionary *) {
    return t == &task && !type;
}
IOService *kpi_IOService_alloc(const OSMetaClass *) {
    return &node;
}
bool kpi_IOService_init(IOService *, OSDictionary *) {
    return true;
}
bool kpi_IORegistryEntry_setPropU64(void *, const char *, uint64_t, unsigned) {
    return true;
}
bool kpi_IORegistryEntry_setPropStr(void *, const char *, const char *) {
    return true;
}
void kpi_IORegistryEntry_setName(void *, const char *, const IORegistryPlane *) {}
bool kpi_IOService_attach(IOService *, IOService *) {
    return true;
}
bool kpi_IOService_start(IOService *, IOService *) {
    return true;
}
void kpi_IOService_registerService(IOService *s, IOOptionBits) {
    CHECK(s == &node);
    reported = true;
}
void kpi_IOService_detach(IOService *, IOService *) {
    std::abort();
}
bool kpi_IOService_terminate(IOService *, IOOptionBits) {
    return true;
}
void kpi_OSObject_release(const OSObject *) {
    std::abort();
}
}
int main() {
    CHECK(publish_client(&provider) && reported);
    auto open = reinterpret_cast<Open>(node.methods[kpi::kSlotNewUserClient4]);
    CHECK(open(&node, &other, nullptr, 0, &client) == kIOReturnNotPrivileged && !client);
    uid = 501;
    CHECK(open(&node, &task, nullptr, 0, &client) == kIOReturnNotPrivileged);
    uid = 88;
    process_name = "WindowServerX";
    CHECK(open(&node, &task, nullptr, 0, &client) == kIOReturnNotPrivileged);
    process_name = "WindowServer";
    CHECK(open(&node, &task, nullptr, 0, &client) == kIOReturnSuccess && references == 1);
    IOUserClient *another = nullptr;
    CHECK(open(&node, &task, nullptr, 0, &another) == kIOReturnExclusiveAccess && !another);
    IOExternalMethodArguments a{};
    CHECK(call(4, a) == kIOReturnBadArgument && call(999, a) == kIOReturnUnsupported);
    uint64_t ticket = 0;
    a.scalarOutput = &ticket;
    a.scalarOutputCount = 1;
    current = &other;
    CHECK(call(4, a) == kIOReturnNotPrivileged);
    current = &task;
    CHECK(call(4, a) == 0 && ticket == 1 && call(4, a) == kIOReturnBusy);
    uint32_t words[record_bytes / 4]{};
    words[0x98 / 4] = 2;
    words[0x9c / 4] = 73;
    words[0x14c / 4] = 1;
    IOExternalMethodArguments packet{};
    packet.structureInput = words;
    packet.structureInputSize = sizeof words;
    CHECK(call(5, packet) == kIOReturnNotReady && !submitted);
    words[0x98 / 4] = 1;
    reject = true;
    CHECK(call(5, packet) == kIOReturnIOError && submitted == 1);
    CHECK(call(91, a) == 0 && !ticket);
    CHECK(call(4, a) == 0 && ticket == 2);
    words[0x98 / 4] = 2;
    reject = false;
    CHECK(call(5, packet) == 0 && submitted == 2 && call(5, packet) == kIOReturnNotReady);
    uint64_t wait_args[2] = {1, 0x80000000};
    IOExternalMethodArguments wait{};
    wait.scalarInput = wait_args;
    wait.scalarInputCount = 2;
    CHECK(call(6, wait) == kIOReturnNotReady);
    wait_args[0] = 2;
    CHECK(call(6, wait) == 0);
    CHECK(call(4, a) == 0 && ticket == 3);
    words[0x98 / 4] = 3;
    close_during_submit = true;
    CHECK(call(5, packet) == 0 && restored == 1 && call(4, a) == kIOReturnNotOpen);
    method<Destroy>(kpi::kSlotDtorD0)(client);
    CHECK(!references && restored == 1);
    uid = 0;
    CHECK(open(&node, &task, nullptr, 0, &client) == 0);
    method<Destroy>(kpi::kSlotDtorD0)(client);
    CHECK(!references && restored == 2);

    // Run the C sender's complete record sequence through the actual IOKit dispatch and compositor.
    program = true;
    close_during_submit = false;
    CHECK(open(&node, &task, nullptr, 0, &client) == 0);
    R3Record record{};
    static_assert(sizeof(record) == record_bytes);
    CHECK(!r3_record(&record, 0, 0, 73, 82));
    CHECK(!r3_record(&record, 0, 1ULL << 32, 73, 82));
    CHECK(!r3_record(&record, R3_STEPS + 1, 1, 73, 82));
    CHECK(!r3_record(&record, 0, 1, 73, 73));
    CHECK(!r3_draw(reinterpret_cast<uint8_t *>(base_image), R3_WIDTH * 4, sizeof base_image - 1, false, 0));
    CHECK(r3_draw(reinterpret_cast<uint8_t *>(mouse_image), R3_CURSOR * 4, sizeof mouse_image, true, 0));
    packet.structureInput = &record;
    for (step = 0; step <= R3_STEPS; ++step) {
        if (step < R3_STEPS && !(step % 3)) {
            CHECK(r3_draw(reinterpret_cast<uint8_t *>(base_image), R3_WIDTH * 4, sizeof base_image, false,
                          step / 3));
            CHECK(base_image[328 * R3_WIDTH + 340] == 0xff45e7db);
            if (step)
                CHECK(std::memcmp(frames[(step - 1) % 2] + 328 * R3_WIDTH, base_image + 328 * R3_WIDTH,
                                  280 * R3_WIDTH * sizeof(uint32_t)) != 0);
        }
        CHECK(call(4, a) == 0 && ticket == step + 1);
        CHECK(r3_record(&record, step, ticket, 73, 82));
        CHECK(call(5, packet) == 0);
        wait_args[0] = ticket;
        CHECK(call(6, wait) == 0 && call(91, a) == 0 && ticket == step + 1);
        for (uint64_t layer = 0; layer < 2; ++layer) {
            auto query = a;
            query.scalarInput = &layer;
            query.scalarInputCount = 1;
            CHECK(call(83, query) == 0 && ticket == (layer ? (step == R3_STEPS ? 0u : 82u) : 73u));
        }
    }
    CHECK(method<Close>(kpi::kSlotUCClientClose)(client) == 0);
    method<Destroy>(kpi::kSlotDtorD0)(client);
    CHECK(!references && restored == 3);
}
