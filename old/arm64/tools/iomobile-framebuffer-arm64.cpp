// Big Sur ARM IOMobileFramebuffer backed by the real boot RAM scanout.
// Packed BGRA8 surfaces are composed on the CPU. This does not expose a GPU.
#include <IOKit/IOLib.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOBSD.h>
#include <IOKit/IOPlatformExpert.h>
#include <pexpert/pexpert.h>
#include <sys/kauth.h>
#include "iosurface-software-scanout.h"

#ifdef RAVYN_RECOVERY_POINTER
#include "IOHIDSystem.h"
extern "C" bool ravyn_start_recovery_mouse(IOService *provider);
#endif
#ifdef RAVYN_RECOVERY_SWAP_TRACE
#include <mach/arm/thread_status.h>
#include <sys/systm.h>

extern "C" arm_saved_state_t *get_user_regs(thread_t);

static void traceClearCaller(uint32_t ticket)
{
    const auto *state = get_user_regs(current_thread());
    if (!state || !is_saved_state64(state))
        return;
    const uint64_t stack = get_saved_state_sp(state);
    uint64_t frame = get_saved_state_fp(state);
    uint64_t callers[8] = {get_saved_state_lr(state)};
    for (unsigned i = 1; i < 8 && frame >= stack && frame - stack < 0x400000 &&
         (frame & 15) == 0; ++i) {
        uint64_t saved[2];
        if (copyin(frame, saved, sizeof saved))
            break;
        callers[i] = saved[1];
        if (saved[0] <= frame)
            break;
        frame = saved[0];
    }
    constexpr uint64_t userAddressMask = 0x7fffffffffffULL;
    for (auto &caller : callers)
        caller &= userAddressMask;
    IOLog("RAVYN-IOMFB clear caller ticket=%u pid=%d pc=%#llx "
          "frames=%#llx,%#llx,%#llx,%#llx,%#llx,%#llx,%#llx,%#llx\n",
          ticket, proc_selfpid(), get_saved_state_pc(state), callers[0], callers[1],
          callers[2], callers[3], callers[4], callers[5], callers[6], callers[7]);
}
#endif

struct ScanoutRect {
    int32_t x, y, width, height;
};
struct ScanoutLayer {
    RavynSoftwareSurface surface;
    ScanoutRect source, destination;
};

class IOMobileFramebuffer final : public IOService {
    OSDeclareDefaultStructors(IOMobileFramebuffer)
public:
    bool start(IOService *provider) override;
    void free() override;
    IOReturn newUserClient(task_t task, void *security, UInt32 type,
        OSDictionary *properties, IOUserClient **handler) override;
    bool present(const ScanoutLayer layers[3], uint32_t background);
    void setPowered(bool value, const ScanoutLayer layers[3], uint32_t background);
    uint32_t width, height, pitch, displayID;
    uint64_t physical;
#ifdef RAVYN_RECOVERY_POINTER
    bool hasPointer() const { return pointerAvailable; }
#endif
private:
    void draw(const ScanoutLayer layers[3], uint32_t background);
    IOLock *frameLock;
    IOMemoryDescriptor *frameMemory;
    IOMemoryMap *frameMapping;
    uint8_t *pixels;
    bool powered;
#ifdef RAVYN_RECOVERY_POINTER
    bool pointerAvailable;
#endif
};

// Expose the implemented framebuffer interface in the IOKit class name.
class IOMobileFramebufferRavynUserClient final : public IOUserClient {
    OSDeclareDefaultStructors(IOMobileFramebufferRavynUserClient)
public:
    bool initWithTask(task_t task, void *security, UInt32 type, OSDictionary *properties) override;
    bool start(IOService *provider) override;
    IOReturn clientClose() override;
    void free() override;
    IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments *args,
        IOExternalMethodDispatch *, OSObject *, void *) override;
private:
    IOReturn dispatch(uint32_t selector, IOExternalMethodArguments *args);
    IOReturn swap(const uint32_t *input);
    task_t owner;
    IOMobileFramebuffer *display;
    IOLock *lock;
    bool closed, swapping;
    uint32_t ticket, background, presentations, completedTicket;
    static constexpr unsigned completionSlots = 16;
    uint32_t completedPollTickets[completionSlots];
    uint64_t logged[2];
    ScanoutLayer layers[3];
#ifdef RAVYN_RECOVERY_POINTER
    void registerHidDisplay();
    void unregisterHidDisplay();
    IOHIDSystem *hidSystem = nullptr;
    uint64_t hidToken = 0;
#endif
#ifdef RAVYN_RECOVERY_SWAP_TRACE
    unsigned tracedClearTransitions = 0;
    unsigned tracedIdleReplays = 0;
#endif
};

OSDefineMetaClassAndStructors(IOMobileFramebuffer, IOService)
OSDefineMetaClassAndStructors(IOMobileFramebufferRavynUserClient, IOUserClient)

bool IOMobileFramebuffer::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;
    PE_Video video = {};
    auto platform = getPlatform();
    if (!platform || platform->getConsoleInfo(&video) != kIOReturnSuccess ||
        !video.v_baseAddr || !video.v_width || !video.v_height ||
        video.v_depth != 32 || video.v_rowBytes < uint64_t(video.v_width) * 4 ||
        uint64_t(video.v_rowBytes) * video.v_height > 64 * 1024 * 1024)
        return false;
    physical = video.v_baseAddr & ~3ULL;
    width = video.v_width;
    height = video.v_height;
    pitch = video.v_rowBytes;
    displayID = static_cast<uint32_t>(getRegistryEntryID());
    frameLock = IOLockAlloc();
    frameMemory = IOMemoryDescriptor::withPhysicalAddress(
        physical, uint64_t(pitch) * height, kIODirectionInOut);
    if (!displayID || !frameLock || !frameMemory)
        return false;
    frameMapping = frameMemory->map();
    if (!frameMapping || !frameMapping->getVirtualAddress())
        return false;
    pixels = reinterpret_cast<uint8_t *>(frameMapping->getVirtualAddress());
    powered = true;
    setName("RavynRAMDisplay");
    setProperty("external", kOSBooleanFalse);
    setProperty("dfr", kOSBooleanFalse);
    setProperty("AppleTV", kOSBooleanFalse);
    setProperty("canvas-width", width, 32);
    setProperty("canvas-height", height, 32);
    setProperty("RavynSoftwareScanout", kOSBooleanTrue);
    registerService();
#ifdef RAVYN_RECOVERY_POINTER
    pointerAvailable = ravyn_start_recovery_mouse(this);
#endif
    IOLog("RAVYN-IOMFB registered real RAM display %ux%u pitch=%u physical=0x%llx id=%u\n",
        width, height, pitch, physical, displayID);
    return true;
}

void IOMobileFramebuffer::free()
{
    if (frameMapping)
        frameMapping->release();
    if (frameMemory)
        frameMemory->release();
    if (frameLock)
        IOLockFree(frameLock);
    IOService::free();
}

void IOMobileFramebuffer::draw(const ScanoutLayer layers[3], uint32_t background)
{
    // Native SwapSetBackgroundColor packs R,G,B,A into consecutive bytes.
    const uint32_t bg = (background & 0xff00ff00U) |
        ((background & 0xffU) << 16) | ((background >> 16) & 0xffU);
    for (uint32_t y = 0; y < height; ++y) {
        auto out = reinterpret_cast<uint32_t *>(pixels + uint64_t(y) * pitch);
        for (uint32_t x = 0; x < width; ++x)
            out[x] = bg;
    }
    for (unsigned index = 0; index < 3; ++index) {
        const auto &layer = layers[index];
        if (!layer.surface.object)
            continue;
        const auto &s = layer.source;
        const auto &d = layer.destination;
        for (int32_t y = 0; y < d.height; ++y) {
            uint32_t sy = s.y + uint64_t(y) * s.height / d.height;
            auto in = reinterpret_cast<const uint32_t *>(
                layer.surface.bytes + uint64_t(sy) * layer.surface.pitch);
            auto out = reinterpret_cast<uint32_t *>(
                pixels + uint64_t(d.y + y) * pitch) + d.x;
            for (int32_t x = 0; x < d.width; ++x) {
                uint32_t sx = s.x + uint64_t(x) * s.width / d.width;
                const uint32_t color = in[sx];
                const uint32_t alpha = color >> 24;
                if (alpha == 255) {
                    out[x] = color;
                } else if (alpha) {
                    // IOSurface BGRA8 uses premultiplied source-over components.
                    const uint32_t old = out[x];
                    uint32_t result = 0xff000000U;
                    for (unsigned shift = 0; shift < 24; shift += 8) {
                        uint32_t c = ((color >> shift) & 255) +
                            ((((old >> shift) & 255) * (255 - alpha) + 127) / 255);
                        result |= (c > 255 ? 255 : c) << shift;
                    }
                    out[x] = result;
                }
            }
        }
    }
    __sync_synchronize();
}

bool IOMobileFramebuffer::present(const ScanoutLayer layers[3], uint32_t background)
{
    IOLockLock(frameLock);
    const bool copied = powered;
    if (copied)
        draw(layers, background);
    IOLockUnlock(frameLock);
    return copied;
}

void IOMobileFramebuffer::setPowered(bool value, const ScanoutLayer layers[3], uint32_t background)
{
    IOLockLock(frameLock);
    powered = value;
    if (powered)
        draw(layers, background);
    else
        bzero(pixels, uint64_t(pitch) * height);
    __sync_synchronize();
    IOLockUnlock(frameLock);
}

bool IOMobileFramebufferRavynUserClient::initWithTask(task_t task, void *security,
    UInt32 type, OSDictionary *properties)
{
    if (!IOUserClient::initWithTask(task, security, type, properties))
        return false;
    owner = task;
    task_reference(owner);
    lock = IOLockAlloc();
    background = 0xff000000U;
    return lock != nullptr;
}

bool IOMobileFramebufferRavynUserClient::start(IOService *provider)
{
    display = OSDynamicCast(IOMobileFramebuffer, provider);
    return display && IOUserClient::start(provider);
}

IOReturn IOMobileFramebufferRavynUserClient::clientClose()
{
    IOLockLock(lock);
    closed = true;
    swapping = false;
#ifdef RAVYN_RECOVERY_POINTER
    unregisterHidDisplay();
#endif
    for (auto &layer : layers)
        ravyn_surface_release(layer.surface);
    IOLockUnlock(lock);
    terminate();
    return kIOReturnSuccess;
}

void IOMobileFramebufferRavynUserClient::free()
{
#ifdef RAVYN_RECOVERY_POINTER
    unregisterHidDisplay();
#endif
    for (auto &layer : layers)
        ravyn_surface_release(layer.surface);
    if (lock)
        IOLockFree(lock);
    if (owner)
        task_deallocate(owner);
    IOUserClient::free();
}

#ifdef RAVYN_RECOVERY_POINTER
void IOMobileFramebufferRavynUserClient::registerHidDisplay()
{
    if (hidSystem || !display->hasPointer() || display->width > INT16_MAX ||
        display->height > INT16_MAX ||
        !IOTaskHasEntitlement(owner, "com.apple.hid.system.server-access"))
        return;

    auto match = IOService::serviceMatching("IOHIDSystem");
    if (!match)
        return;
    auto service = IOService::copyMatchingService(match);
    match->release();
    auto hid = OSDynamicCast(IOHIDSystem, service);
    if (!hid) {
        OSSafeReleaseNULL(service);
        return;
    }

    // The caller is the live display owner. Use the same PID-owned virtual
    // screen slot as the legacy WindowServer client and use scanout geometry.
    uint64_t token = 0;
    IOReturn result = hid->extRegisterVirtualDisplay(&token, nullptr, nullptr, nullptr, nullptr, nullptr);
    auto handle = reinterpret_cast<void *>(static_cast<uintptr_t>(token));
    if (result == kIOReturnSuccess && token) {
        result = hid->extSetVirtualDisplayBounds(handle, nullptr,
            reinterpret_cast<void *>(static_cast<uintptr_t>(display->width)), nullptr,
            reinterpret_cast<void *>(static_cast<uintptr_t>(display->height)), nullptr);
        if (result == kIOReturnSuccess) {
            hidSystem = hid;
            hidToken = token;
            // WindowServer can request cursor enable before any screen has
            // bounds. Repeat it through the native gate when the screen is ready.
            IOReturn cursor = hid->setCursorEnable(reinterpret_cast<void *>(1),
                nullptr, nullptr, nullptr, nullptr, nullptr);
            IOLog("RAVYN-IOMFB HID display bounds %ux%u token=%llu cursor=%#x\n",
                  display->width, display->height, hidToken, cursor);
            return;
        }
        hid->extUnregisterVirtualDisplay(handle, nullptr, nullptr, nullptr, nullptr, nullptr);
    }
    service->release();
    IOLog("RAVYN-IOMFB HID display registration failed %#x\n", result);
}

void IOMobileFramebufferRavynUserClient::unregisterHidDisplay()
{
    if (!hidSystem)
        return;
    hidSystem->extUnregisterVirtualDisplay(
        reinterpret_cast<void *>(static_cast<uintptr_t>(hidToken)),
        nullptr, nullptr, nullptr, nullptr, nullptr);
    OSSafeReleaseNULL(hidSystem);
    hidToken = 0;
}
#endif

static bool containsRect(const ScanoutRect &r, uint32_t width, uint32_t height)
{
    return r.x >= 0 && r.y >= 0 && r.width > 0 && r.height > 0 &&
        uint64_t(r.x) + r.width <= width && uint64_t(r.y) + r.height <= height;
}

IOReturn IOMobileFramebufferRavynUserClient::swap(const uint32_t *input)
{
    if (!swapping)
        return kIOReturnNotReady;
    if (input[0x50 / 4] != ticket)
        return kIOReturnBadArgument;
    swapping = false;
    const uint32_t updates = input[0xd8 / 4];
    uint32_t disabled = input[0xdc / 4];
    if ((updates | disabled) & ~0x80000007U)
        return kIOReturnUnsupported;

    // Big Sur's SetIdleBuffer submits layer zero with a real IOSurface,
    // then sets mode 8 and the hardware layer-disable bit to enable replay.
    // This RAM display keeps scanning the supplied buffer while idle.
    const bool idleReplay = input[0x104 / 4] == 8;
    if (idleReplay) {
        if (updates != 1 || disabled != 1 || !input[0x54 / 4])
            return kIOReturnBadArgument;
        disabled = 0;
    }
    ScanoutLayer changed[3] = {};
    IOReturn ret = kIOReturnSuccess;
    for (unsigned i = 0; i < 3; ++i) {
        if (!(updates & (1U << i)) || (disabled & (1U << i)))
            continue;
        auto &layer = changed[i];
        const uint32_t id = input[0x54 / 4 + i];
        if (!ravyn_surface_copy_for_task(owner, id, layer.surface)) {
            ret = kIOReturnNotFound;
            break;
        }
        // Native kern_SwapSetLayer clips destination coordinates and stores
        // source at +0x60, destination at +0xa8 relative to the inline payload.
        bcopy(input + 0x60 / 4 + i * 4, &layer.source, sizeof(ScanoutRect));
        bcopy(input + 0xa8 / 4 + i * 4, &layer.destination, sizeof(ScanoutRect));
        if (!containsRect(layer.source, layer.surface.width, layer.surface.height) ||
            !containsRect(layer.destination, display->width, display->height)) {
            ret = kIOReturnBadArgument;
            break;
        }
        if (layer.surface.bytesPerElement != 4 || layer.surface.pixelFormat != 0x42475241U ||
            layer.surface.pitch < uint64_t(layer.surface.width) * 4 ||
            layer.surface.length < uint64_t(layer.surface.pitch) * layer.surface.height ||
            input[0xe8 / 4 + i] != 0 || input[0x90 / 4 + i] != 1 ||
            input[0x9c / 4 + i] != 0) {
            ret = kIOReturnUnsupported;
            break;
        }
    }
    if (ret == kIOReturnSuccess) {
#ifdef RAVYN_RECOVERY_SWAP_TRACE
        const bool hadLayer = layers[0].surface.object || layers[1].surface.object ||
            layers[2].surface.object;
#endif
        for (unsigned i = 0; i < 3; ++i) {
            if (!(updates & (1U << i)))
                continue;
            ravyn_surface_release(layers[i].surface);
            layers[i] = changed[i];
            changed[i] = {};
        }
        if (updates & 0x80000000U)
            background = input[0xe0 / 4];
#ifdef RAVYN_RECOVERY_SWAP_TRACE
        if (idleReplay && tracedIdleReplays < 12) {
            ++tracedIdleReplays;
            IOLog("RAVYN-IOMFB idle replay ticket=%u surface=%u\n",
                  ticket, layers[0].surface.id);
        }
        if (hadLayer && !layers[0].surface.object && !layers[1].surface.object &&
            !layers[2].surface.object && tracedClearTransitions < 32) {
            ++tracedClearTransitions;
            traceClearCaller(ticket);
            IOLog("RAVYN-IOMFB native clear ticket=%u updates=%#x disabled=%#x "
                  "ids=%u,%u,%u background=%#x\n", ticket, updates, disabled,
                  input[0x54 / 4], input[0x58 / 4], input[0x5c / 4], background);
        }
#endif
        if (display->present(layers, background)) {
            completedTicket = ticket;
            completedPollTickets[ticket % completionSlots] = ticket;
        }
        if (presentations++ < 8)
            IOLog("RAVYN-IOMFB presented ticket=%u updates=%#x surfaces=%u,%u,%u\n",
                ticket, updates, layers[0].surface.id, layers[1].surface.id, layers[2].surface.id);
    } else {
        static unsigned rejected;
        if (__atomic_fetch_add(&rejected, 1, __ATOMIC_RELAXED) < 12)
            IOLog("RAVYN-IOMFB rejected swap ticket=%u ret=%#x mask=%#x/%#x ids=%u,%u,%u source=%d,%d,%d,%d dest=%d,%d,%d,%d format=%#x\n",
                ticket, ret, updates, disabled, input[0x54 / 4], input[0x54 / 4 + 1],
                input[0x54 / 4 + 2], changed[0].source.x, changed[0].source.y,
                changed[0].source.width, changed[0].source.height, changed[0].destination.x,
                changed[0].destination.y, changed[0].destination.width, changed[0].destination.height,
                changed[0].surface.pixelFormat);
    }
    for (auto &layer : changed)
        ravyn_surface_release(layer.surface);
    return ret;
}

IOReturn IOMobileFramebufferRavynUserClient::dispatch(uint32_t selector, IOExternalMethodArguments *args)
{
    if (selector == 4) {
        if (swapping)
            return kIOReturnBusy;
        if (!++ticket) {
            bzero(completedPollTickets, sizeof(completedPollTickets));
            completedTicket = 0;
            ++ticket;
        }
        completedPollTickets[ticket % completionSlots] = 0;
        swapping = true;
        args->scalarOutput[0] = ticket;
        return kIOReturnSuccess;
    }
    if (selector == 5)
        return swap(static_cast<const uint32_t *>(args->structureInput));
    if (selector == 6) {
        const uint64_t requested = args->scalarInput[0];
        const uint64_t mode = args->scalarInput[1];
        if (!requested || requested > UINT32_MAX)
            return kIOReturnBadArgument;
        if (args->scalarInput[2] != 0)
            return kIOReturnUnsupported;
        // QuartzCore polls in-flight slots with either high-bit mode.
        // Keep exact recent copies so a newer frame cannot complete a gap.
        if (mode == 0x80000000U || mode == 0x80000001U)
            return completedPollTickets[requested % completionSlots] == requested ?
                kIOReturnSuccess : kIOReturnNotReady;
        if (mode == 1)
            return requested == completedTicket ? kIOReturnSuccess : kIOReturnNotReady;
        return kIOReturnUnsupported;
    }
    if (selector == 7 || selector == 8) {
        args->scalarOutput[0] = selector == 7 ? display->displayID : display->width;
        if (selector == 8)
            args->scalarOutput[1] = display->height;
        return kIOReturnSuccess;
    }
    if (selector == 12) {
        if (args->scalarInput[0] > 1)
            return kIOReturnUnsupported;
        display->setPowered(args->scalarInput[0] != 0, layers, background);
#ifdef RAVYN_RECOVERY_POINTER
        if (args->scalarInput[0])
            registerHidDisplay();
#endif
        return kIOReturnSuccess;
    }
    if (selector == 29) {
        auto out = static_cast<uint32_t *>(args->structureOutput);
        out[0] = display->width;
        out[1] = display->height;
        return kIOReturnSuccess;
    }
    if (selector == 83) {
        uint64_t index = args->scalarInput[0];
        if (index >= 3)
            return kIOReturnBadArgument;
        if (!layers[index].surface.object)
            return kIOReturnNotFound;
        mach_port_name_t name = 0;
        IOReturn ret = ravyn_surface_copy_port(owner, layers[index].surface, &name);
        if (ret == kIOReturnSuccess)
            args->scalarOutput[0] = name;
        return ret;
    }
    return kIOReturnUnsupported;
}

IOReturn IOMobileFramebufferRavynUserClient::externalMethod(uint32_t selector,
    IOExternalMethodArguments *args, IOExternalMethodDispatch *, OSObject *, void *)
{
    if (current_task() != owner)
        return kIOReturnNotPermitted;
    IOLockLock(lock);
    if (closed) {
        IOLockUnlock(lock);
        return kIOReturnNotOpen;
    }
    if (selector < 128 && !(logged[selector / 64] & (1ULL << (selector % 64)))) {
        logged[selector / 64] |= 1ULL << (selector % 64);
        IOLog("RAVYN-IOMFB method=%u scalar=%u/%u inline=%u/%u async=%p values=%llu,%llu,%llu,%llu\n",
            selector, args->scalarInputCount, args->scalarOutputCount,
            args->structureInputSize, args->structureOutputSize, static_cast<void *>(args->asyncWakePort),
            args->scalarInputCount > 0 ? args->scalarInput[0] : 0,
            args->scalarInputCount > 1 ? args->scalarInput[1] : 0,
            args->scalarInputCount > 2 ? args->scalarInput[2] : 0,
            args->scalarInputCount > 3 ? args->scalarInput[3] : 0);
    }
    // Scalar input, inline input, scalar output, inline output.
    static constexpr uint32_t methods[][5] = {
        {4,0,0,1,0}, {5,0,0x274,0,0}, {6,3,0,0,0}, {7,0,0,1,0}, {8,0,0,2,0},
        {12,1,0,0,0}, {29,0,0,0,8}, {83,1,0,1,0},
    };
    IOReturn ret = kIOReturnUnsupported;
    for (const auto &method : methods) {
        if (selector != method[0])
            continue;
        if (args->scalarInputCount != method[1] || args->structureInputSize != method[2] ||
            args->scalarOutputCount != method[3] || args->structureOutputSize != method[4] ||
            args->structureInputDescriptor || args->structureOutputDescriptor || args->asyncWakePort)
            ret = kIOReturnBadArgument;
        else
            ret = dispatch(selector, args);
        break;
    }
    IOLockUnlock(lock);
    return ret;
}

IOReturn IOMobileFramebuffer::newUserClient(task_t task, void *security, UInt32 type,
    OSDictionary *properties, IOUserClient **handler)
{
    if (type)
        return kIOReturnUnsupported;
    if (!kauth_cred_issuser(kauth_cred_get()) &&
        !IOTaskHasEntitlement(task, "com.apple.hid.system.server-access"))
        return kIOReturnNotPrivileged;
    auto client = OSTypeAlloc(IOMobileFramebufferRavynUserClient);
    if (!client)
        return kIOReturnNoMemory;
    if (!client->initWithTask(task, security, type, properties) || !client->attach(this)) {
        client->release();
        return kIOReturnNoMemory;
    }
    if (!client->start(this)) {
        client->detach(this);
        client->release();
        return kIOReturnNotReady;
    }
    *handler = client;
    IOLog("RAVYN-IOMFB native display client opened\n");
    return kIOReturnSuccess;
}

bool ravyn_mobile_framebuffer_start(IOService *provider)
{
    auto display = OSTypeAlloc(IOMobileFramebuffer);
    if (!display)
        return false;
    bool attached = display->init() && display->attach(provider);
    bool started = attached && display->start(provider);
    if (attached && !started)
        display->detach(provider);
    display->release();
    return started;
}
