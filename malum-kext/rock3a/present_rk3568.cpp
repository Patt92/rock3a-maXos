// ROCK 3A, fixed Smart0 -> VP0. Never alias the XNU console. Only our prepared
// contiguous buffers can be fetched by VOP2; never program a client-supplied PA.
#include "display_rk3568.hpp"
#include "malum_platform.hpp"
#include "present_service_rk3568.hpp"

namespace ravyn::display::rock3a::present {
namespace {
struct Clock {
    uint64_t now_us() const noexcept { return now_usec(); }
    void delay_us(uint32_t us) const noexcept { kpi_IODelay(us); }
} clock;

// Single-boot lifetime. Even an ambiguous latch must never release a DMA target.
MmioRegion vo{}, tx{};
platform::DeviceDmaRegion buffers[2]{};
uint32_t *pixels[2]{};
Composer *composer = nullptr;
Output output{};
IOSurfaceRoot *root = nullptr;
constexpr size_t capacity = (bytes + kHostPageSize - 1) & ~(kHostPageSize - 1);

template <class T> void release(T *p) noexcept {
    if (p) kpi_OSObject_release(reinterpret_cast<const OSObject *>(p));
}

// Retain the surface and mapping for exactly one synchronous CPU copy. Never cache IDs
// as pointers. The source must have no plane table, border or allocation offset.
struct Source {
    IOSurface *surface = nullptr;
    IOMemoryMap *mapping = nullptr;
    scanout::Image image{};
    uint32_t format = bgra;
    ~Source() {
        release(mapping);
        release(surface);
    }
    // client: a WindowServer surface, read only. The boot self-test maps its own surfaces writable.
    IOReturn map(IOSurface *retained, bool pointer, bool client) noexcept {
        surface = retained;
        if (!surface) return kIOReturnNotFound;
        auto *md = kpi_IOSurface_getMemoryDescriptor(surface);
        if (!md) return kIOReturnNotReady;
        const Layout layout{kpi_IOSurface_getWidth(surface),           kpi_IOSurface_getHeight(surface),
                            kpi_IOSurface_getBytesPerRow(surface),     kpi_IOSurface_getAllocSize(surface),
                            kpi_IOMemoryDescriptor_getLength(md),      kpi_IOSurface_getPixelFormat(surface),
                            kpi_IOSurface_getBytesPerElement(surface), kpi_IOSurface_getPlaneCount(surface)};
        if (!layout.valid(pointer) || kpi_IOSurface_getBaseOffset(surface) ||
            kpi_IOSurface_getAllocOffset(surface) || kpi_IOSurface_getElementWidth(surface) != 1 ||
            kpi_IOSurface_getElementHeight(surface) != 1) {
            static unsigned notes = 0;
            if (notes < 3) {
                ++notes;
                klog("[ROCK3A-GUI] layout rejected %llux%llu pitch=%llu format=0x%x bpe=%u planes=%u "
                     "alloc=%llu md=%llu\n",
                     layout.width, layout.height, layout.pitch, layout.format, layout.element, layout.planes,
                     layout.allocation, layout.descriptor);
            }
            return kIOReturnUnsupported;
        }
        // WindowServer's framebuffer surfaces are not CPU-cacheable, and the default kernel mapping
        // inherits that: a 1080p RGBA16F read took 1.3 s (about 210 ns per load). Read client surfaces
        // through a read-only write-back alias instead, cleaned and invalidated first, so the read sees
        // what the client wrote even while its lines are still dirty in a CPU cache (the A55 caches do
        // not snoop uncached reads). The uncached pointer read showed an old pointer image next to the
        // current one (docs/ROCK3A.md). Nothing writes the alias, so it never holds dirty lines.
        const bool cached = client;
        mapping = kpi_IOMemoryDescriptor_map(md, map_options(client));
        if (!mapping || kpi_IOMemoryMap_getLength(mapping) < layout.allocation) return kIOReturnIOError;
        const auto addr = kpi_IOMemoryMap_getVirtualAddress(mapping);
        if (!addr || (addr & 3) || addr > UINTPTR_MAX - layout.allocation) return kIOReturnIOError;
        if (cached) cpu_cache_clean_inv(reinterpret_cast<void *>(addr), layout.allocation);
        image = {reinterpret_cast<const uint8_t *>(addr), uint32_t(layout.width), uint32_t(layout.height),
                 uint32_t(layout.pitch), layout.allocation};
        format = layout.format;
        return kIOReturnSuccess;
    }
};

IOReturn draw(const Request &request, const Source &desktop, scanout::Image pointer) noexcept {
    if (output.fault || !linked() || !owns(vo, output.address())) return kIOReturnOffline;
    const auto *front = output.front < 0 ? nullptr : pixels[output.front];
    auto *back = pixels[output.next()];
    const uint64_t start = now_usec();
    if (!composer->compose(request, desktop.image, desktop.format, pointer, front, back))
        return kIOReturnBadArgument;
    // The RGBA16Float conversion runs on the CPU in the swap path; log its first frame times.
    static unsigned timed = 0;
    if (request.desktop && desktop.format == rgha && timed < 3) {
        ++timed;
        klog("[ROCK3A-GUI] RGBA16F desktop converted in %llu us\n", now_usec() - start);
    }
    // Non-coherent VOP2: publish all dirty cache lines before CFG_DONE. Only a fresh
    // frame after the address latch makes the previous buffer writable again.
    cpu_cache_clean_inv(back, bytes);
    if (!output.flip(vo, clock)) {
        output.fault = true;
        klog("[ROCK3A-GUI] flip unconfirmed cfg=0x%x raw=0x%x; buffers pinned\n", vo.rd32(vop2::kCfg),
             vo.rd32(vop2::kRaw));
        return kIOReturnIOError;
    }
    return kIOReturnSuccess;
}

bool number(OSObject *dict, const char *name, uint32_t value) noexcept {
    auto *n = kpi_OSNumber_withNumber(value, 32);
    const bool ok = n && kpi_OSDictionary_setObject(dict, name, n);
    release(n);
    return ok;
}

IOReturn make_source(Source &source, bool pointer) noexcept {
    const uint32_t width = pointer ? 64 : kWidth, height = pointer ? 64 : kHeight;
    auto *d = kpi_OSDictionary_withCapacity(6);
    if (!d) return kIOReturnNoMemory;
    const bool valid = number(d, "IOSurfaceWidth", width) && number(d, "IOSurfaceHeight", height) &&
                       number(d, "IOSurfaceBytesPerRow", width * 4) &&
                       number(d, "IOSurfaceBytesPerElement", 4) && number(d, "IOSurfacePixelFormat", bgra) &&
                       number(d, "IOSurfaceAllocSize", width * height * 4);
    auto *s =
        valid ? kpi_IOSurfaceRoot_createSurface(root, kpi_kernel_task, reinterpret_cast<OSDictionary *>(d))
              : nullptr;
    release(d);
    if (!s) return kIOReturnNoMemory;
    const auto rc = source.map(s, pointer, false);
    if (rc) return rc;
    auto &image = source.image;
    if (image.width != width || image.height != height) return kIOReturnBadArgument;
    // Diagnostic only: a generated BGRA ramp and a translucent white pointer.
    for (unsigned y = 0; y < height; ++y) {
        auto *row = reinterpret_cast<uint32_t *>(const_cast<uint8_t *>(image.pixels) + y * image.pitch);
        for (unsigned x = 0; x < width; ++x) {
            if (pointer)
                row[x] = x <= y / 2 && y < 60 ? (x < 3 || x + 3 > y / 2 ? 0xff000000u : 0xe0e0e0e0u) : 0;
            else {
                const unsigned band = x * 3 / width;
                const unsigned value = 48 + 207 * y / height;
                row[x] = 0xff000000u | (value << (16 - 8 * band));
            }
        }
    }
    return kIOReturnSuccess;
}

// Never invoked on a regular boot. Exercise real IOSurface allocation, mapping,
// cursor-only updates and both DMA slots before any client can own presentation.
IOReturn exercise(unsigned &flips) noexcept {
    Source base, pointer;
    if (auto rc = make_source(base, false)) {
        klog("[ROCK3A-GUI] desktop IOSurface failed rc=0x%x\n", rc);
        return rc;
    }
    if (auto rc = make_source(pointer, true)) {
        klog("[ROCK3A-GUI] cursor IOSurface failed rc=0x%x\n", rc);
        return rc;
    }
    const uint32_t id = kpi_IOSurface_getSurfaceID(base.surface),
                   cursor_id = kpi_IOSurface_getSurfaceID(pointer.surface);
    if (!id || !cursor_id || id == cursor_id) return kIOReturnNotReady;
    Request r{1, id, true, {cursor_id, {0, 0, 64, 64}, {0, 508, 64, 64}}};
    for (int i = 0; i < 10; ++i) {
        r.pointer.destination.x = 64 + i * 192;
        if (auto rc = draw(r, base, pointer.image)) return rc;
        ++flips;
        r.desktop = 0;
        kpi_IOSleep(200);
    }
    return kIOReturnSuccess;
}

bool prepare() noexcept {
    if (!vo.map(vop2::kPa, vop2::kSize) || !tx.map(hdmi::kPa, hdmi::kSize) || !linked() ||
        !owns(vo, kFramebuffer))
        return false;
    auto *matching = kpi_IOService_serviceMatching("IOSurfaceRoot", nullptr);
    if (!matching) return false;
    root = reinterpret_cast<IOSurfaceRoot *>(kpi_IOService_copyMatchingService(matching));
    release(matching);
    if (!root || !kpi_kernel_task) return false;
    for (unsigned i = 0; i < 2; ++i) {
        auto &b = buffers[i];
        if (!b.alloc(capacity, kHostPageSize) || !dma_range(b.phys, capacity)) return false;
        pixels[i] = static_cast<uint32_t *>(kpi_IOBufferMemoryDescriptor_getBytesNoCopy(b.desc));
        if (!pixels[i] || (reinterpret_cast<uintptr_t>(pixels[i]) & 3)) return false;
        output.pa[i] = static_cast<uint32_t>(b.phys);
    }
    if (buffers[0].phys + capacity > buffers[1].phys && buffers[1].phys + capacity > buffers[0].phys)
        return false;
    composer = static_cast<Composer *>(kpi_IOMallocData(sizeof(Composer)));
    if (!composer) return false;
    mem_zero(composer, sizeof(Composer));
    return true;
}

void discard() noexcept {
    // An unconfirmed transfer may still be read by the display controller.
    if (!output.fault && output.front < 0) {
        for (auto &buffer : buffers)
            buffer.release();
    }
    if (composer) kpi_IOFreeData(composer, sizeof(Composer));
    composer = nullptr;
    release(root);
    root = nullptr;
}
} // namespace

bool linked() noexcept {
    return hdmi::Tx<MmioRegion>{tx}.linked();
}

bool restore_console() noexcept {
    if (output.fault || (output.front >= 0 && !output.flip(vo, clock, true))) {
        output.fault = true;
        return false;
    }
    composer->rect = {};
    composer->has_frame = false;
    return owns(vo, kFramebuffer);
}

IOReturn submit(task_t task, const Request &r) noexcept {
    if (!task || task != kpi_current_task() || !root || !composer) return kIOReturnNotPrivileged;
    if (output.fault) return kIOReturnOffline;
    if (!r.desktop && !composer->has_frame) return kIOReturnNotReady;
    Source base, mouse;
    if (r.desktop) {
        if (auto rc = base.map(kpi_IOSurfaceRoot_lookupSurface(root, r.desktop, task), false, true)) return rc;
    }
    if (r.cursor_changed && r.pointer.surface) {
        if (auto rc = mouse.map(kpi_IOSurfaceRoot_lookupSurface(root, r.pointer.surface, task), true, true))
            return rc;
    }
    return draw(r, base, mouse.image);
}

void run(IOService *provider) noexcept {
    const int rc = kpi_OSKextLoadKextWithIdentifier("com.apple.iokit.IOSurface");
    if (rc || !prepare()) {
        klog("[ROCK3A-GUI] presentation unavailable load=0x%x root=%u dma=%u/%u\n", rc, root != nullptr,
             pixels[0] != nullptr, pixels[1] != nullptr);
        discard();
        return;
    }
    uint32_t test = 0;
    if (kpi_PE_parse_boot_argn("rock3a_present_test", &test, sizeof(test)) && test == 1) {
        klog("[ROCK3A-GUI] starting IOSurface test: 2 private 1080p buffers\n");
        unsigned flips = 0;
        const auto status = exercise(flips);
        const bool restored = restore_console();
        klog("[ROCK3A-GUI] IOSurface test rc=0x%x flips=%u console=%u\n", status, flips, restored);
        if (!restored) {
            discard();
            return;
        }
    }
    uint32_t framebuffer = 0;
    const bool mobile = kpi_PE_parse_boot_argn("rock3a_mfb", &framebuffer, sizeof(framebuffer)) && framebuffer == 1;
    if (!(mobile ? mfb::publish(provider) : publish_client(provider))) {
        klog("[ROCK3A-GUI] presentation service unavailable\n");
        discard();
    }
}
} // namespace ravyn::display::rock3a::present

namespace ravyn::display::rock3a {
void start_presentation() noexcept {
    if (auto *provider = boot_provider())
        present::run(provider);
    else
        klog("[ROCK3A-GUI] presentation skipped: no boot display provider\n");
}
} // namespace ravyn::display::rock3a
