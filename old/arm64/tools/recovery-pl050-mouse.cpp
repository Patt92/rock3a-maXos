// PL050 mouse transport for the optional QEMU Recovery reference machine.
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <kern/clock.h>
#include <pexpert/device_tree.h>
#include <pexpert/pexpert.h>
#include "IOHIPointing.h"

class RavynPL050Mouse final : public IOHIPointing {
    OSDeclareDefaultStructors(RavynPL050Mouse)
public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;
    IOItemCount buttonCount() override { return 3; }
private:
    static void poll(OSObject *owner, IOTimerEventSource *timer);
    void consume(uint8_t byte);
    bool command(uint8_t byte);
    void stopPolling();

    IOMemoryDescriptor *memory_ = nullptr;
    IOMemoryMap *mapping_ = nullptr;
    IOWorkLoop *loop_ = nullptr;
    IOTimerEventSource *timer_ = nullptr;
    volatile uint32_t *registers_ = nullptr;
    bool attachedTimer_ = false;
    uint8_t packet_[3] = {};
    unsigned packetLength_ = 0;
    unsigned loggedPackets_ = 0;
};

OSDefineMetaClassAndStructors(RavynPL050Mouse, IOHIPointing)

namespace {
constexpr unsigned control = 0;
constexpr unsigned status = 1;
constexpr unsigned data = 2;
constexpr uint32_t rxFull = 1U << 4;
constexpr uint32_t kmiEnable = 1U << 2;
constexpr uint32_t pollMilliseconds = 12;
}

bool RavynPL050Mouse::command(uint8_t byte)
{
    registers_[data] = byte;
    for (unsigned attempt = 0; attempt < 100; ++attempt) {
        if (registers_[status] & rxFull)
            return static_cast<uint8_t>(registers_[data]) == 0xfa;
        IODelay(20);
    }
    return false;
}

bool RavynPL050Mouse::start(IOService *provider)
{
    DTEntry entry;
    void *value = nullptr;
    unsigned length = 0;
    uint64_t range[2];
    if (DTFindEntry("name", "ravyn-pl050-mouse", &entry) != kSuccess ||
        DTGetProperty(entry, "reg", &value, &length) != kSuccess ||
        length != sizeof range)
        return false;
    memcpy(range, value, sizeof range);
    if (range[0] != 0x10090d0000ULL || range[1] != 0x1000)
        return false;

    memory_ = IOMemoryDescriptor::withPhysicalAddress(range[0], range[1], kIODirectionInOut);
    mapping_ = memory_ ? memory_->map(kIOMapInhibitCache) : nullptr;
    if (!mapping_ || !mapping_->getVirtualAddress())
        return false;
    registers_ = reinterpret_cast<volatile uint32_t *>(mapping_->getVirtualAddress());
    if (registers_[0xfe0 / 4] != 0x50 || registers_[0xfe4 / 4] != 0x10)
        return false;

    loop_ = IOWorkLoop::workLoop();
    timer_ = IOTimerEventSource::timerEventSource(this, poll);
    if (!loop_ || !timer_ || loop_->addEventSource(timer_) != kIOReturnSuccess)
        return false;
    attachedTimer_ = true;
    registers_[control] = kmiEnable;
    if (!command(0xf6) || !command(0xf4))
        return false;

    setName("Ravyn QEMU PL050 Mouse");
    if (!IOHIPointing::start(provider))
        return false;
    timer_->setTimeoutMS(pollMilliseconds);
    IOLog("RAVYN-PL050 mouse streaming enabled\n");
    return true;
}

void RavynPL050Mouse::stopPolling()
{
    if (attachedTimer_) {
        timer_->disable();
        timer_->cancelTimeout();
        loop_->removeEventSource(timer_);
        attachedTimer_ = false;
        registers_[control] = 0;
    }
}

void RavynPL050Mouse::stop(IOService *provider)
{
    stopPolling();
    IOHIPointing::stop(provider);
}

void RavynPL050Mouse::free()
{
    stopPolling();
    OSSafeReleaseNULL(timer_);
    OSSafeReleaseNULL(loop_);
    OSSafeReleaseNULL(mapping_);
    OSSafeReleaseNULL(memory_);
    IOHIPointing::free();
}

void RavynPL050Mouse::poll(OSObject *owner, IOTimerEventSource *timer)
{
    auto mouse = static_cast<RavynPL050Mouse *>(owner);
    for (unsigned budget = 0; budget < 64 && (mouse->registers_[status] & rxFull); ++budget)
        mouse->consume(static_cast<uint8_t>(mouse->registers_[data]));
    timer->setTimeoutMS(pollMilliseconds);
}

void RavynPL050Mouse::consume(uint8_t byte)
{
    if (!packetLength_ && !(byte & 0x08))
        return;
    packet_[packetLength_++] = byte;
    if (packetLength_ != sizeof packet_)
        return;
    packetLength_ = 0;

    const unsigned flags = packet_[0];
    const int dx = flags & 0x40 ? 0 : static_cast<int>(packet_[1]) - ((flags & 0x10) ? 256 : 0);
    const int dy = flags & 0x80 ? 0 : ((flags & 0x20) ? 256 : 0) - static_cast<int>(packet_[2]);
    const unsigned buttons = flags & 7;
    AbsoluteTime now;
    clock_get_uptime(&now);
    dispatchRelativePointerEvent(dx, dy, buttons, now);
    if (loggedPackets_ < 12) {
        ++loggedPackets_;
        IOLog("RAVYN-PL050 packet dx=%d dy=%d buttons=%u\n", dx, dy, buttons);
    }
}

extern "C" bool ravyn_start_recovery_mouse(IOService *provider)
{
    auto mouse = new RavynPL050Mouse;
    if (!mouse)
        return false;
    const bool attached = mouse->init() && mouse->attach(provider);
    const bool started = attached && mouse->start(provider);
    if (attached && !started)
        mouse->detach(provider);
    mouse->release();
    return started;
}
