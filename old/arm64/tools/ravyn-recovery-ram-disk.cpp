/* Real IOKit block device for ARM Recovery storage.
 * Operates in persistent MMIO mode when attached to the paravirtual
 * ravyn-recovery-disk device, or falls back to an independent volatile
 * RAM disk if the hardware device is not present in the device tree. */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/storage/IOBlockStorageDevice.h>
#include <pexpert/device_tree.h>
#include <pexpert/pexpert.h>

class RavynRecoveryRAMDisk final : public IOBlockStorageDevice {
    OSDeclareDefaultStructors(RavynRecoveryRAMDisk)
public:
    bool start(IOService *) override;
    void stop(IOService *) override;
    void free() override;
    IOReturn doEjectMedia() override { return kIOReturnUnsupported; }
    IOReturn doFormatMedia(UInt64) override { return kIOReturnUnsupported; }
    UInt32 doGetFormatCapacities(UInt64 *, UInt32) const override;
    char *getVendorString() override { static char v[] = "ravynOS"; return v; }
    char *getProductString() override {
        static char p[] = "Recovery Persistent Disk";
        static char r[] = "Recovery Test RAM Disk";
        return persistent_ ? p : r;
    }
    char *getRevisionString() override { static char v[] = "1"; return v; }
    char *getAdditionalDeviceInfoString() override {
        static char p[] = "Persistent MMIO";
        static char v[] = "Volatile";
        return persistent_ ? p : v;
    }
    IOReturn reportBlockSize(UInt64 *) override;
    IOReturn reportMaxValidBlock(UInt64 *) override;
    IOReturn reportMediaState(bool *, bool *) override;
    IOReturn reportEjectability(bool *) override;
    IOReturn reportRemovability(bool *) override;
    IOReturn reportWriteProtection(bool *) override;
    IOReturn doAsyncReadWrite(IOMemoryDescriptor *, UInt64, UInt64,
        IOStorageAttributes *, IOStorageCompletion *) override;
    IOReturn doSynchronize(UInt64, UInt64, IOStorageSynchronizeOptions) override;
private:
    enum : UInt64 {
        blockSize = 512,
        maxChunkSectors = 64 * 1024 / blockSize,
    };
    IOLock *lock_ = nullptr;
    IOMemoryDescriptor *memory_ = nullptr;
    IOMemoryMap *mapping_ = nullptr;
    volatile uint32_t *registers_ = nullptr;
    volatile uint8_t *buffer_ = nullptr;
    UInt8 *volatileBytes_ = nullptr;
    UInt64 capacity_ = 32 * 1024 * 1024;
    UInt64 blockCount_ = (32 * 1024 * 1024) / blockSize;
    bool persistent_ = false;
    bool online_ = false;
};

OSDefineMetaClassAndStructors(RavynRecoveryRAMDisk, IOBlockStorageDevice)

bool RavynRecoveryRAMDisk::start(IOService *provider)
{
    int enabled = 0;
    const bool ramDiskArg = PE_parse_boot_argn("ravyn_recovery_ram_disk", &enabled, sizeof(enabled)) && (enabled == 1);
    const bool diskArg = PE_parse_boot_argn("ravyn_recovery_disk", &enabled, sizeof(enabled)) && (enabled == 1);
    if ((!ramDiskArg && !diskArg) || !IOBlockStorageDevice::start(provider))
        return false;

    lock_ = IOLockAlloc();
    if (!lock_)
        return false;

    // Check device tree for persistent MMIO block device
    DTEntry entry;
    void *value = nullptr;
    unsigned length = 0;
    uint64_t range[2];
    if (DTFindEntry("name", "ravyn-recovery-disk", &entry) == kSuccess &&
        DTGetProperty(entry, "reg", &value, &length) == kSuccess &&
        length == sizeof(range)) {
        memcpy(range, value, sizeof(range));
        if (range[0] == 0x10090e0000ULL && range[1] == 0x20000ULL) {
            memory_ = IOMemoryDescriptor::withPhysicalAddress(range[0], range[1], kIODirectionInOut);
            mapping_ = memory_ ? memory_->map(kIOMapInhibitCache) : nullptr;
            if (mapping_ && mapping_->getVirtualAddress()) {
                registers_ = reinterpret_cast<volatile uint32_t *>(mapping_->getVirtualAddress());
                if (registers_[0] == 0x52564E44) {
                    persistent_ = true;
                    buffer_ = reinterpret_cast<volatile uint8_t *>(mapping_->getVirtualAddress()) + 0x1000;
                    const uint64_t cap_lo = registers_[0x08 / 4];
                    const uint64_t cap_hi = registers_[0x0C / 4];
                    capacity_ = (cap_hi << 32) | cap_lo;
                    blockCount_ = capacity_ / blockSize;
                }
            }
        }
    }

    if (persistent_) {
        IOLog("RAVYN RECOVERY DISK: persistent MMIO online, %llu bytes, %llu sectors\n",
              capacity_, blockCount_);
    } else {
        volatileBytes_ = static_cast<UInt8 *>(IOMalloc(capacity_));
        if (!volatileBytes_)
            return false;
        bzero(volatileBytes_, capacity_);
        IOLog("RAVYN RAM DISK: online, %llu bytes, independent volatile storage\n", capacity_);
    }

    online_ = true;
    registerService();
    return true;
}

void RavynRecoveryRAMDisk::stop(IOService *provider)
{
    if (lock_) {
        IOLockLock(lock_);
        online_ = false;
        IOLockUnlock(lock_);
    }
    IOBlockStorageDevice::stop(provider);
}

void RavynRecoveryRAMDisk::free()
{
    if (volatileBytes_) {
        IOFree(volatileBytes_, capacity_);
        volatileBytes_ = nullptr;
    }
    OSSafeReleaseNULL(mapping_);
    OSSafeReleaseNULL(memory_);
    if (lock_) {
        IOLockFree(lock_);
        lock_ = nullptr;
    }
    IOBlockStorageDevice::free();
}

UInt32 RavynRecoveryRAMDisk::doGetFormatCapacities(UInt64 *values, UInt32 count) const
{
    if (!values)
        return 1;
    if (!count)
        return 0;
    values[0] = capacity_;
    return 1;
}

IOReturn RavynRecoveryRAMDisk::reportBlockSize(UInt64 *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = blockSize;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportMaxValidBlock(UInt64 *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = blockCount_ ? (blockCount_ - 1) : 0;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportMediaState(bool *present, bool *changed)
{
    if (!present || !lock_) return kIOReturnBadArgument;
    IOLockLock(lock_);
    *present = online_;
    IOLockUnlock(lock_);
    if (changed) *changed = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportEjectability(bool *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportRemovability(bool *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportWriteProtection(bool *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::doAsyncReadWrite(IOMemoryDescriptor *buffer,
    UInt64 block, UInt64 count, IOStorageAttributes *, IOStorageCompletion *completion)
{
    if (!buffer || !completion || !completion->action || !lock_ || !count ||
        block >= blockCount_ || count > blockCount_ - block)
        return kIOReturnBadArgument;
    const IOByteCount length = count * blockSize;
    const IODirection direction = buffer->getDirection();
    if (buffer->getLength() < length ||
        (direction != kIODirectionIn && direction != kIODirectionOut))
        return kIOReturnBadArgument;

    IOLockLock(lock_);
    if (!online_) {
        IOLockUnlock(lock_);
        return kIOReturnOffline;
    }

    if (!persistent_) {
        UInt8 *start = volatileBytes_ + block * blockSize;
        const IOByteCount copied = direction == kIODirectionIn ?
            buffer->writeBytes(0, start, length) : buffer->readBytes(0, start, length);
        IOLockUnlock(lock_);
        IOStorage::complete(completion, copied == length ? kIOReturnSuccess : kIOReturnUnderrun, copied);
        return kIOReturnSuccess;
    }

    UInt64 currentBlock = block;
    UInt64 remainingSectors = count;
    IOByteCount bufferOffset = 0;
    bool success = true;

    while (remainingSectors > 0) {
        const UInt64 chunk = (remainingSectors > maxChunkSectors) ? maxChunkSectors : remainingSectors;
        const IOByteCount chunkBytes = chunk * blockSize;

        registers_[0x18 / 4] = static_cast<uint32_t>(currentBlock & 0xFFFFFFFF);
        registers_[0x1C / 4] = static_cast<uint32_t>(currentBlock >> 32);
        registers_[0x20 / 4] = static_cast<uint32_t>(chunk);

        if (direction == kIODirectionIn) {
            registers_[0x24 / 4] = 1;
            if (registers_[0x28 / 4] != 0) {
                success = false;
                break;
            }
            const IOByteCount copied = buffer->writeBytes(bufferOffset,
                const_cast<const void *>(reinterpret_cast<volatile void *>(buffer_)), chunkBytes);
            if (copied != chunkBytes) {
                success = false;
                break;
            }
        } else {
            const IOByteCount copied = buffer->readBytes(bufferOffset,
                const_cast<void *>(reinterpret_cast<volatile void *>(buffer_)), chunkBytes);
            if (copied != chunkBytes) {
                success = false;
                break;
            }
            registers_[0x24 / 4] = 2;
            if (registers_[0x28 / 4] != 0) {
                success = false;
                break;
            }
        }

        currentBlock += chunk;
        remainingSectors -= chunk;
        bufferOffset += chunkBytes;
    }

    IOLockUnlock(lock_);
    IOStorage::complete(completion, success ? kIOReturnSuccess : kIOReturnIOError, bufferOffset);
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::doSynchronize(UInt64 block, UInt64 count,
    IOStorageSynchronizeOptions)
{
    if (!lock_ || block > blockCount_ || count > blockCount_ - block)
        return kIOReturnBadArgument;

    IOLockLock(lock_);
    if (!online_) {
        IOLockUnlock(lock_);
        return kIOReturnOffline;
    }

    if (persistent_) {
        registers_[0x24 / 4] = 3;
        const uint32_t status = registers_[0x28 / 4];
        IOLockUnlock(lock_);
        return status == 0 ? kIOReturnSuccess : kIOReturnIOError;
    }

    IOLockUnlock(lock_);
    return kIOReturnSuccess;
}
