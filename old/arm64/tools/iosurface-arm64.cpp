// The experimental ARM Recovery IOSurface ABI for packed software surfaces.
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#include <libkern/c++/OSSerialize.h>
#include <libkern/c++/OSUnserialize.h>
#include <mach/mach_interface.h>
#include <mach/vm_param.h>
#include <pexpert/pexpert.h>
#include "iosurface-software-scanout.h"

static constexpr uint32_t rowAlignment = 64;
static constexpr uint32_t maxDimension = 8192;
static constexpr uint32_t maxSurfaceBytes = 64 * 1024 * 1024;
static constexpr uint64_t maxClientBytes = 128 * 1024 * 1024;
static constexpr unsigned maxClientSurfaces = 512;
class RavynSurfaceMapping;
static IOLock *surfaceRegistryLock;
static RavynSurfaceMapping *surfaceRegistry;
static uint32_t nextSurfaceID;
extern bool ravyn_mobile_framebuffer_start(IOService *provider);

struct SurfaceLimits {
    uint32_t rowAlignmentMask;
    uint32_t offsetAlignmentMask;
    uint32_t maximumWidth;
    uint32_t maximumHeight;
    uint32_t maximumBytes;
    uint8_t clientStateWritable;
    uint8_t reserved;
    uint16_t version;
};
static_assert(sizeof(SurfaceLimits) == 0x18, "Big Sur IOSurface limits");

struct SurfaceInfo {
    uint64_t pixels;
    uint64_t sharedState;
    uint64_t clientState;
    uint32_t id;
    uint32_t allocationSize;
    uint32_t width;
    uint32_t height;
    uint32_t bytesPerRow;
    uint32_t offset;
    uint32_t pixelFormat;
    uint32_t mappedLength;
    uint32_t planeCount;
    uint32_t flags;
    uint16_t bytesPerElement;
    uint8_t elementWidth;
    uint8_t elementHeight;
    uint32_t cacheMode;
    uint32_t seed;
    uint8_t remaining[0xf60 - 0x4c];
};
static_assert(sizeof(SurfaceInfo) == 0xf60, "Big Sur IOSurface creation result");
static_assert(__builtin_offsetof(SurfaceInfo, seed) == 0x48, "Big Sur IOSurface seed");
static_assert(__builtin_offsetof(SurfaceInfo, bytesPerRow) == 0x28, "Big Sur packed stride");
static_assert(__builtin_offsetof(SurfaceInfo, bytesPerElement) == 0x40, "Big Sur element size");
static_assert(__builtin_offsetof(SurfaceInfo, cacheMode) == 0x44, "Big Sur cache mode");

struct SurfaceState {
    uint8_t reserved[0xc];
    uint32_t seed;
    uint32_t reserved2;
    uint32_t useCount;
    uint32_t propertiesSeed;
    uint32_t ycbcrMatrix;
    uint8_t reserved3[0x30 - 0x20];
    uint8_t bulk[0x68];
};
static_assert(__builtin_offsetof(SurfaceState, propertiesSeed) == 0x18, "property seed");
static_assert(__builtin_offsetof(SurfaceState, ycbcrMatrix) == 0x1c, "YCbCr metadata");
static_assert(__builtin_offsetof(SurfaceState, bulk) == 0x30, "color/spatial metadata");

class RavynSurface final : public OSObject {
    OSDeclareDefaultStructors(RavynSurface)
public:
    bool allocate(OSDictionary *properties);
    void free() override;
    IOBufferMemoryDescriptor *pixels;
    IOBufferMemoryDescriptor *stateMemory;
    IOBufferMemoryDescriptor *clientMemory;
    OSDictionary *attachments;
    IOLock *metadataLock;
    SurfaceState *state;
    SurfaceInfo info;
};

class RavynSurfaceMapping final : public OSObject {
    OSDeclareDefaultStructors(RavynSurfaceMapping)
public:
    bool map(RavynSurface *surface, task_t task);
    void free() override;
    void describe(SurfaceInfo *result);
    RavynSurface *surface;
    IOMemoryMap *pixels;
    IOMemoryMap *sharedState;
    IOMemoryMap *clientState;
    uint32_t useCount;
    task_t owner;
    RavynSurfaceMapping *registryNext;
    bool registered;
    void publish();
};

class RavynSurfacePort final : public OSObject {
    OSDeclareDefaultStructors(RavynSurfacePort)
public:
    bool hold(RavynSurface *surface);
    void free() override;
    RavynSurface *surface;
};

// Expose the implemented surface interface in the IOKit class name.
class IOSurfaceRavynUserClient final : public IOUserClient {
    OSDeclareDefaultStructors(IOSurfaceRavynUserClient)
public:
    bool initWithTask(task_t task, void *security, UInt32 type, OSDictionary *properties) override;
    IOReturn clientClose() override;
    void free() override;
    bool mapGraphicsPage(IOBufferMemoryDescriptor *page);
    IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments *args,
                            IOExternalMethodDispatch *dispatch, OSObject *target,
                            void *reference) override;
private:
    IOReturn dispatch(uint32_t selector, IOExternalMethodArguments *args);
    IOReturn create(const IOExternalMethodArguments *args, SurfaceInfo *result);
    IOReturn setValue(const IOExternalMethodArguments *args);
    IOReturn removeValue(const IOExternalMethodArguments *args);
    IOReturn insert(RavynSurface *surface, SurfaceInfo *result);
    RavynSurfaceMapping *find(uint64_t id, unsigned *index = nullptr);
    task_t owner;
    IOLock *lock;
    OSArray *mappings;
    IOMemoryMap *graphicsPage;
    uint64_t mappedBytes;
    bool closed;
};

class IOSurfaceRoot final : public IOService {
    OSDeclareDefaultStructors(IOSurfaceRoot)
public:
    bool start(IOService *provider) override;
    void free() override;
    IOReturn newUserClient(task_t task, void *security, UInt32 type,
                           OSDictionary *properties, IOUserClient **handler) override;
private:
    IOBufferMemoryDescriptor *graphicsPage;
};

OSDefineMetaClassAndStructors(RavynSurface, OSObject)
OSDefineMetaClassAndStructors(RavynSurfaceMapping, OSObject)
OSDefineMetaClassAndStructors(RavynSurfacePort, OSObject)
OSDefineMetaClassAndStructors(IOSurfaceRavynUserClient, IOUserClient)
OSDefineMetaClassAndStructors(IOSurfaceRoot, IOService)

static bool readNumber(OSDictionary *properties, const char *key, uint32_t &value)
{
    OSObject *object = properties->getObject(key);
    if (!object)
        return true;
    auto number = OSDynamicCast(OSNumber, object);
    if (!number || number->unsigned64BitValue() > UINT32_MAX)
        return false;
    value = number->unsigned32BitValue();
    return true;
}

bool RavynSurface::allocate(OSDictionary *properties)
{
    if (!OSObject::init())
        return false;
    uint32_t width = 0, height = 0, bytesPerElement = 0, row = 0, alloc = 0, format = 0;
    uint32_t elementWidth = 1, elementHeight = 1;
    if (properties->getObject("IOSurfacePlaneInfo") ||
        properties->getObject("IOSurfaceAddress") ||
        properties->getObject("IOSurfaceAddressRanges") ||
        properties->getObject("IOSurfaceOffset") ||
        properties->getObject("IOSurfaceMemoryRegion") ||
        properties->getObject("IOSurfaceSuperbuffer") ||
        properties->getObject("IOSurfaceIsGlobal") == kOSBooleanTrue ||
        !readNumber(properties, "IOSurfaceWidth", width) ||
        !readNumber(properties, "IOSurfaceHeight", height) ||
        !readNumber(properties, "IOSurfaceBytesPerElement", bytesPerElement) ||
        !readNumber(properties, "IOSurfaceElementWidth", elementWidth) ||
        !readNumber(properties, "IOSurfaceElementHeight", elementHeight) ||
        !readNumber(properties, "IOSurfaceBytesPerRow", row) ||
        !readNumber(properties, "IOSurfaceAllocSize", alloc) ||
        !readNumber(properties, "IOSurfacePixelFormat", format))
        return false;

    // A few framework clients request a raw byte buffer using allocation size alone.
    if (!width && !height && alloc) {
        width = alloc;
        height = 1;
        bytesPerElement = 1;
    } else if (width > maxDimension || height > maxDimension) {
        return false;
    }
    if (!width || !height || !bytesPerElement || bytesPerElement > 16 ||
        elementWidth != 1 || elementHeight != 1)
        return false;

    const uint64_t minimumRow = uint64_t(width) * bytesPerElement;
    if (!row && minimumRow <= maxSurfaceBytes)
        row = (minimumRow + rowAlignment - 1) & ~(rowAlignment - 1);
    const uint64_t required = uint64_t(row) * height;
    if (row < minimumRow || required > maxSurfaceBytes || (alloc && alloc < required))
        return false;
    if (!alloc)
        alloc = required;
    if (alloc > maxSurfaceBytes)
        return false;

    const uint32_t mapped = (alloc + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1);
    pixels = IOBufferMemoryDescriptor::withOptions(kIODirectionInOut | kIOMemoryPageable |
                                                  kIOMemoryKernelUserShared, mapped, PAGE_SIZE);
    stateMemory = IOBufferMemoryDescriptor::withOptions(kIOMemoryKernelUserShared, PAGE_SIZE, PAGE_SIZE);
    clientMemory = IOBufferMemoryDescriptor::withOptions(kIOMemoryKernelUserShared, PAGE_SIZE, PAGE_SIZE);
    attachments = OSDictionary::withCapacity(4);
    metadataLock = IOLockAlloc();
    if (!pixels || !stateMemory || !clientMemory || !attachments || !metadataLock)
        return false;
    state = static_cast<SurfaceState *>(stateMemory->getBytesNoCopy());
    if (!state)
        return false;
    bzero(state, PAGE_SIZE);
    bzero(clientMemory->getBytesNoCopy(), PAGE_SIZE);
    info = {};
    info.id = __atomic_add_fetch(&nextSurfaceID, 1, __ATOMIC_RELAXED);
    if (!info.id)
        return false;
    info.width = width;
    info.height = height;
    info.bytesPerElement = bytesPerElement;
    info.elementWidth = elementWidth;
    info.elementHeight = elementHeight;
    info.bytesPerRow = row;
    info.pixelFormat = format;
    info.allocationSize = alloc;
    info.mappedLength = mapped;
    return true;
}

void RavynSurface::free()
{
    if (attachments)
        attachments->release();
    if (clientMemory)
        clientMemory->release();
    if (metadataLock)
        IOLockFree(metadataLock);
    if (stateMemory)
        stateMemory->release();
    if (pixels)
        pixels->release();
    OSObject::free();
}

bool RavynSurfaceMapping::map(RavynSurface *object, task_t task)
{
    if (!OSObject::init())
        return false;
    owner = task;
    surface = object;
    surface->retain();
    pixels = surface->pixels->createMappingInTask(task, 0, kIOMapAnywhere);
    sharedState = surface->stateMemory->createMappingInTask(task, 0, kIOMapAnywhere | kIOMapReadOnly);
    // One surface owns its indexed-timestamp page across all client mappings.
    clientState = surface->clientMemory->createMappingInTask(task, 0, kIOMapAnywhere | kIOMapReadOnly);
    return pixels && sharedState && clientState;
}

void RavynSurfaceMapping::describe(SurfaceInfo *result)
{
    IOLockLock(surface->metadataLock);
    *result = surface->info;
    IOLockUnlock(surface->metadataLock);
    result->pixels = pixels->getAddress();
    result->sharedState = sharedState->getAddress();
    result->clientState = clientState->getAddress();
    result->seed = __atomic_load_n(&surface->state->seed, __ATOMIC_ACQUIRE);
}

void RavynSurfaceMapping::publish()
{
    IOLockLock(surfaceRegistryLock);
    registryNext = surfaceRegistry;
    surfaceRegistry = this;
    registered = true;
    IOLockUnlock(surfaceRegistryLock);
}

void RavynSurfaceMapping::free()
{
    // Client lock -> registry lock. Lookups retain only the surface and never
    // acquire a client lock, so closing/releasing a mapping cannot invert locks.
    if (registered) {
        IOLockLock(surfaceRegistryLock);
        auto link = &surfaceRegistry;
        while (*link && *link != this)
            link = &(*link)->registryNext;
        if (*link)
            *link = registryNext;
        registered = false;
        IOLockUnlock(surfaceRegistryLock);
    }
    if (pixels)
        pixels->release();
    if (sharedState)
        sharedState->release();
    if (clientState)
        clientState->release();
    if (surface) {
        if (useCount)
            __atomic_sub_fetch(&surface->state->useCount, useCount, __ATOMIC_RELEASE);
        surface->release();
    }
    OSObject::free();
}

bool RavynSurfacePort::hold(RavynSurface *object)
{
    if (!OSObject::init())
        return false;
    surface = object;
    surface->retain();
    __atomic_add_fetch(&surface->state->useCount, 1, __ATOMIC_RELEASE);
    return true;
}

void RavynSurfacePort::free()
{
    if (surface) {
        __atomic_sub_fetch(&surface->state->useCount, 1, __ATOMIC_RELEASE);
        surface->release();
    }
    OSObject::free();
}

bool IOSurfaceRavynUserClient::initWithTask(task_t task, void *security, UInt32 type,
                                         OSDictionary *properties)
{
    if (!IOUserClient::initWithTask(task, security, type, properties))
        return false;
    owner = task;
    task_reference(owner);
    lock = IOLockAlloc();
    mappings = OSArray::withCapacity(4);
    return lock && mappings;
}

IOReturn IOSurfaceRavynUserClient::clientClose()
{
    IOLockLock(lock);
    closed = true;
    mappings->flushCollection();
    mappedBytes = 0;
    IOLockUnlock(lock);
    terminate();
    return kIOReturnSuccess;
}

bool IOSurfaceRavynUserClient::mapGraphicsPage(IOBufferMemoryDescriptor *page)
{
    graphicsPage = page->createMappingInTask(owner, 0, kIOMapAnywhere | kIOMapReadOnly);
    return graphicsPage != nullptr;
}

void IOSurfaceRavynUserClient::free()
{
    if (graphicsPage)
        graphicsPage->release();
    if (mappings)
        mappings->release();
    if (lock)
        IOLockFree(lock);
    if (owner)
        task_deallocate(owner);
    IOUserClient::free();
}

RavynSurfaceMapping *IOSurfaceRavynUserClient::find(uint64_t id, unsigned *index)
{
    for (unsigned i = 0; i < mappings->getCount(); ++i) {
        auto mapping = static_cast<RavynSurfaceMapping *>(mappings->getObject(i));
        if (mapping->surface->info.id == id) {
            if (index)
                *index = i;
            return mapping;
        }
    }
    return nullptr;
}

IOReturn IOSurfaceRavynUserClient::insert(RavynSurface *surface, SurfaceInfo *result)
{
    auto existing = find(surface->info.id);
    if (existing) {
        existing->describe(result);
        return kIOReturnSuccess;
    }
    if (mappings->getCount() >= maxClientSurfaces ||
        mappedBytes + surface->info.mappedLength > maxClientBytes)
        return kIOReturnNoResources;
    auto mapping = OSTypeAlloc(RavynSurfaceMapping);
    if (!mapping)
        return kIOReturnNoMemory;
    const bool mapped = mapping->map(surface, owner) && mappings->setObject(mapping);
    if (mapped) {
        mapping->publish();
        mappedBytes += surface->info.mappedLength;
        mapping->describe(result);
    }
    mapping->release();
    return mapped ? kIOReturnSuccess : kIOReturnNoMemory;
}

IOReturn IOSurfaceRavynUserClient::create(const IOExternalMethodArguments *args, SurfaceInfo *result)
{
    auto descriptor = args->structureInputDescriptor;
    const size_t length = descriptor ? descriptor->getLength() : args->structureInputSize;
    if (!length || length > 65536)
        return kIOReturnBadArgument;
    char *copied = nullptr;
    const char *bytes = static_cast<const char *>(args->structureInput);
    if (descriptor) {
        copied = static_cast<char *>(IOMalloc(length));
        if (!copied)
            return kIOReturnNoMemory;
        bytes = descriptor->readBytes(0, copied, length) == length ? copied : nullptr;
    }
    auto object = bytes ? OSUnserializeXML(bytes, length) : nullptr;
    if (copied)
        IOFree(copied, length);
    auto properties = OSDynamicCast(OSDictionary, object);
    IOReturn ret = kIOReturnBadArgument;
    if (properties) {
        auto surface = OSTypeAlloc(RavynSurface);
        if (surface) {
            if (surface->allocate(properties))
                ret = insert(surface, result);
            surface->release();
        } else {
            ret = kIOReturnNoMemory;
        }
    }
#if DEBUG || DEVELOPMENT
    int trace = 0;
    static unsigned rejectedProperties;
    if (ret != kIOReturnSuccess && properties &&
        PE_parse_boot_argn("ravyn_recovery_surface_trace", &trace, sizeof(trace)) && trace == 1 &&
        __atomic_fetch_add(&rejectedProperties, 1, __ATOMIC_RELAXED) < 8) {
        auto xml = OSSerialize::withCapacity(2048);
        if (xml) {
            if (properties->serialize(xml))
                IOLog("RAVYN-IOSURFACE rejected properties: %.4096s\n", xml->text());
            xml->release();
        }
    }
#endif
    if (object)
        object->release();
    if (ret == kIOReturnSuccess)
        IOLog("RAVYN-IOSURFACE create id=%u %ux%u row=%u bytes=%u\n",
              result->id, result->width, result->height, result->bytesPerRow, result->allocationSize);
    return ret;
}

IOReturn IOSurfaceRavynUserClient::setValue(const IOExternalMethodArguments *args)
{
    auto descriptor = args->structureInputDescriptor;
    const size_t length = descriptor ? descriptor->getLength() : args->structureInputSize;
    if (length < 12 || length > 65536)
        return kIOReturnBadArgument;
    char *copied = nullptr;
    const char *bytes = static_cast<const char *>(args->structureInput);
    if (descriptor) {
        copied = static_cast<char *>(IOMalloc(length));
        if (!copied)
            return kIOReturnNoMemory;
        bytes = descriptor->readBytes(0, copied, length) == length ? copied : nullptr;
    }
    uint32_t id = 0;
    OSObject *object = nullptr;
    if (bytes) {
        bcopy(bytes, &id, sizeof(id));
        object = OSUnserializeXML(bytes + 8, length - 8);
    }
    if (copied)
        IOFree(copied, length);
    auto array = OSDynamicCast(OSArray, object);
    auto mapping = find(id);
    IOReturn ret = mapping ? kIOReturnBadArgument : kIOReturnNotFound;
    if (mapping && array && (array->getCount() == 1 || array->getCount() == 2)) {
        auto value = array->getObject(0);
        auto key = array->getCount() == 2 ? OSDynamicCast(OSString, array->getObject(1)) : nullptr;
        auto values = array->getCount() == 1 ? OSDynamicCast(OSDictionary, value) : nullptr;
        if (value && (key || values)) {
            auto surface = mapping->surface;
            IOLockLock(surface->metadataLock);
            auto updated = OSDictionary::withDictionary(surface->attachments);
            auto serialized = OSSerialize::binaryWithCapacity(256);
            bool changed = updated && (key ? updated->setObject(key, value) : updated->merge(values));
            if (changed && updated->getCount() <= 64 && serialized &&
                updated->serialize(serialized) && serialized->getLength() <= 65536) {
                auto old = surface->attachments;
                surface->attachments = updated;
                updated = nullptr;
                old->release();
                uint32_t seed = __atomic_add_fetch(&surface->state->propertiesSeed, 1, __ATOMIC_RELEASE);
                *static_cast<uint32_t *>(args->structureOutput) = seed;
                ret = kIOReturnSuccess;
            } else if (!updated || !serialized) {
                ret = kIOReturnNoMemory;
            } else {
                ret = kIOReturnNoResources;
            }
            if (serialized)
                serialized->release();
            if (updated)
                updated->release();
            IOLockUnlock(surface->metadataLock);
        }
    }
    if (object)
        object->release();
    return ret;
}

IOReturn IOSurfaceRavynUserClient::removeValue(const IOExternalMethodArguments *args)
{
    auto descriptor = args->structureInputDescriptor;
    const size_t length = descriptor ? descriptor->getLength() : args->structureInputSize;
    if (length < 9 || length > 65536)
        return kIOReturnBadArgument;
    char *copied = nullptr;
    const char *bytes = static_cast<const char *>(args->structureInput);
    if (descriptor) {
        copied = static_cast<char *>(IOMalloc(length));
        if (!copied)
            return kIOReturnNoMemory;
        bytes = descriptor->readBytes(0, copied, length) == length ? copied : nullptr;
    }
    IOReturn ret = kIOReturnBadArgument;
    if (bytes && bytes[length - 1] == '\0') {
        uint32_t id;
        bcopy(bytes, &id, sizeof(id));
        auto mapping = find(id);
        ret = kIOReturnNotFound;
        if (mapping) {
            auto surface = mapping->surface;
            const char *key = bytes + 8;
            IOLockLock(surface->metadataLock);
            bool changed = key[0] ? surface->attachments->getObject(key) != nullptr :
                surface->attachments->getCount() != 0;
            if (key[0])
                surface->attachments->removeObject(key);
            else
                surface->attachments->flushCollection();
            uint32_t seed = changed ?
                __atomic_add_fetch(&surface->state->propertiesSeed, 1, __ATOMIC_RELEASE) :
                __atomic_load_n(&surface->state->propertiesSeed, __ATOMIC_ACQUIRE);
            *static_cast<uint32_t *>(args->structureOutput) = seed;
            IOLockUnlock(surface->metadataLock);
            ret = kIOReturnSuccess;
        }
    }
    if (copied)
        IOFree(copied, length);
    return ret;
}

IOReturn IOSurfaceRavynUserClient::externalMethod(uint32_t selector, IOExternalMethodArguments *args,
                                                IOExternalMethodDispatch *, OSObject *, void *)
{
    // Scalar input count, inline input bytes, scalar output count, inline output bytes.
    static constexpr uint32_t methods[][5] = {
        {0, 0, kIOUCVariableStructureSize, 0, sizeof(SurfaceInfo)},
        {1, 1, 0, 0, 0},
        {2, 0, 12, 0, sizeof(SurfaceInfo)},
        {3, 0, 12, 0, sizeof(uint32_t)},
        {4, 1, 0, 0, sizeof(SurfaceInfo)},
        {5, 2, 0, 0, 0},
        {9, 0, kIOUCVariableStructureSize, 0, sizeof(uint32_t)},
        {11, 0, kIOUCVariableStructureSize, 0, sizeof(uint32_t)},
        {27, 0, 0x80, 0, 0},
        {28, 1, 0, 0, 0x80},
        {33, 3, 0, 0, 0},
        {13, 0, 0, 0, sizeof(SurfaceLimits)},
        {14, 1, 0, 0, 0},
        {15, 1, 0, 0, 0},
        {16, 1, 0, 1, 0},
        {32, 0, 0, 1, 0},
        {34, 1, 0, 0, sizeof(SurfaceInfo)},
        {35, 2, 0, 1, 0},
    };
    if (current_task() != owner)
        return kIOReturnNotPermitted;
    for (const auto &method : methods) {
        if (selector != method[0])
            continue;
        if (args->scalarInputCount != method[1] ||
            (method[2] != kIOUCVariableStructureSize && (args->structureInputDescriptor ||
                                                       args->structureInputSize != method[2])) ||
            args->scalarOutputCount != method[3] ||
            args->structureOutputDescriptor || args->structureOutputSize != method[4] ||
            args->asyncWakePort)
            return kIOReturnBadArgument;

        IOLockLock(lock);
        IOReturn ret = closed ? kIOReturnNotOpen : dispatch(selector, args);
        IOLockUnlock(lock);
        static unsigned errorLogs;
        if (ret != kIOReturnSuccess && __atomic_fetch_add(&errorLogs, 1, __ATOMIC_RELAXED) < 24)
            IOLog("RAVYN-IOSURFACE selector=%u result=0x%x scalar-id=%llu inline=%u\n",
                  selector, ret, args->scalarInputCount ? args->scalarInput[0] : 0,
                  args->structureInputSize);
        return ret;
    }
    static uint64_t unsupportedLogged;
    if (selector < 64 && !(__atomic_fetch_or(&unsupportedLogged, 1ULL << selector, __ATOMIC_RELAXED) & (1ULL << selector)))
        IOLog("RAVYN-IOSURFACE unsupported selector=%u\n", selector);
    return kIOReturnUnsupported;
}

IOReturn IOSurfaceRavynUserClient::dispatch(uint32_t selector, IOExternalMethodArguments *args)
{
    auto result = static_cast<SurfaceInfo *>(args->structureOutput);
    if (selector == 0)
        return create(args, result);
    if (selector == 9)
        return setValue(args);
    if (selector == 11)
        return removeValue(args);
    if (selector == 13) {
        *static_cast<SurfaceLimits *>(args->structureOutput) =
            {rowAlignment - 1, PAGE_SIZE - 1, maxDimension, maxDimension, maxSurfaceBytes, 0, 0, 1};
        IOLog("RAVYN-IOSURFACE limits v1 row=%u page=%u\n", rowAlignment, unsigned(PAGE_SIZE));
        return kIOReturnSuccess;
    }
    if (selector == 32) {
        args->scalarOutput[0] = graphicsPage->getAddress();
        IOLog("RAVYN-IOSURFACE graphics communication page mapped\n");
        return kIOReturnSuccess;
    }
    if (selector == 34) {
        if (args->scalarInput[0] > UINT32_MAX)
            return kIOReturnBadArgument;
        OSObject *object = nullptr;
        auto ret = copyObjectForPortNameInTask(owner, args->scalarInput[0], &object);
        if (ret != kIOReturnSuccess)
            return ret;
        auto port = OSDynamicCast(RavynSurfacePort, object);
        if (!port) {
            ret = kIOReturnBadArgument;
        } else if (auto existing = find(port->surface->info.id)) {
            // The native library uses this sentinel to retain its cached
            // IOSurfaceClient instead of constructing a duplicate owner.
            existing->describe(result);
            result->pixels = UINT64_MAX;
            ret = kIOReturnSuccess;
        } else {
            ret = insert(port->surface, result);
        }
        object->release();
        return ret;
    }

    unsigned index = 0;
    auto lockInput = static_cast<const uint32_t *>(args->structureInput);
    // Empty inline input may still have a nonnull pointer for scalar calls.
    uint64_t id = (selector == 2 || selector == 3) ? lockInput[0] :
        selector == 27 ? lockInput[0x78 / sizeof(uint32_t)] : args->scalarInput[0];
    auto mapping = find(id, &index);
    if (!mapping)
        return kIOReturnNotFound;
    auto surface = mapping->surface;
    switch (selector) {
    case 1:
        mappedBytes -= surface->info.mappedLength;
        mappings->removeObject(index);
        return kIOReturnSuccess;
    case 2:
    case 4:
        mapping->describe(result);
        return kIOReturnSuccess;
    case 3: {
        constexpr uint32_t readOnly = 1;
        uint32_t seed = (lockInput[1] & readOnly) ?
            __atomic_load_n(&surface->state->seed, __ATOMIC_ACQUIRE) :
            __atomic_add_fetch(&surface->state->seed, 1, __ATOMIC_RELEASE);
        *static_cast<uint32_t *>(args->structureOutput) = seed;
        return kIOReturnSuccess;
    }
    case 5:
        if (args->scalarInput[1] > UINT32_MAX)
            return kIOReturnBadArgument;
        IOLockLock(surface->metadataLock);
        surface->state->bulk[0x3a] = uint8_t(args->scalarInput[1]);
        __atomic_store_n(&surface->state->ycbcrMatrix, uint32_t(args->scalarInput[1]), __ATOMIC_RELEASE);
        IOLockUnlock(surface->metadataLock);
        return kIOReturnSuccess;
    case 27: {
        static constexpr uint8_t offsets[] = {0,0x20,0x30,0x38,0x39,0x3a,0x3b,0x3c,0x3d,0x3e,0x3f,0x40,0x58,0x5c,0x64};
        static constexpr uint8_t lengths[] = {0x20,0x10,8,1,1,1,1,1,1,1,1,0x18,4,8,1};
        auto bytes = static_cast<const uint8_t *>(args->structureInput);
        uint64_t mask;
        bcopy(bytes + 0x70, &mask, sizeof(mask));
        IOLockLock(surface->metadataLock);
        for (unsigned i = 0; i < sizeof(offsets); ++i) {
            if (mask & (1ULL << i))
                bcopy(bytes + offsets[i], surface->state->bulk + offsets[i], lengths[i]);
        }
        if (mask & (1ULL << 5)) {
            surface->state->ycbcrMatrix = surface->state->bulk[0x3a];
        }
        __atomic_thread_fence(__ATOMIC_RELEASE);
        IOLockUnlock(surface->metadataLock);
        return kIOReturnSuccess;
    }
    case 28:
        bzero(args->structureOutput, 0x80);
        IOLockLock(surface->metadataLock);
        bcopy(surface->state->bulk, args->structureOutput, 0x68);
        IOLockUnlock(surface->metadataLock);
        return kIOReturnSuccess;
    case 33:
        if (args->scalarInput[1] >= 4)
            return kIOReturnBadArgument;
        __atomic_store_n(static_cast<uint64_t *>(surface->clientMemory->getBytesNoCopy()) +
                         args->scalarInput[1], args->scalarInput[2], __ATOMIC_RELEASE);
        return kIOReturnSuccess;
    case 14:
        if (mapping->useCount >= UINT16_MAX)
            return kIOReturnNoResources;
        ++mapping->useCount;
        __atomic_add_fetch(&surface->state->useCount, 1, __ATOMIC_RELEASE);
        return kIOReturnSuccess;
    case 15:
        if (!mapping->useCount)
            return kIOReturnBadArgument;
        --mapping->useCount;
        __atomic_sub_fetch(&surface->state->useCount, 1, __ATOMIC_RELEASE);
        return kIOReturnSuccess;
    case 16:
        args->scalarOutput[0] = __atomic_load_n(&surface->state->useCount, __ATOMIC_ACQUIRE);
        return kIOReturnSuccess;
    case 35: {
        if (args->scalarInput[1])
            return kIOReturnUnsupported;
        auto port = OSTypeAlloc(RavynSurfacePort);
        if (!port)
            return kIOReturnNoMemory;
        mach_port_name_t name = 0;
        IOReturn ret = kIOReturnNoMemory;
        if (port->hold(surface))
            ret = copyPortNameForObjectInTask(owner, port, &name);
        port->release();
        if (ret == kIOReturnSuccess)
            args->scalarOutput[0] = name;
        return ret;
    }
    }
    return kIOReturnUnsupported;
}

bool IOSurfaceRoot::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;
    auto registryLock = IOLockAlloc();
    if (!registryLock)
        return false;
    IOLock *expected = nullptr;
    if (!__atomic_compare_exchange_n(&surfaceRegistryLock, &expected, registryLock,
                                    false, __ATOMIC_RELEASE, __ATOMIC_RELAXED))
        IOLockFree(registryLock);
    // With no graphics accelerator attached, the shared graphics counters
    // start at zero. Export the same page read-only to each connection.
    graphicsPage = IOBufferMemoryDescriptor::withOptions(kIOMemoryKernelUserShared, PAGE_SIZE, PAGE_SIZE);
    if (!graphicsPage)
        return false;
    void *bytes = graphicsPage->getBytesNoCopy();
    if (!bytes)
        return false;
    bzero(bytes, PAGE_SIZE);
    setName("IOSurfaceRoot");
    registerService();
    IOLog("RAVYN-IOSURFACE registered packed software surface service\n");
    if (!ravyn_mobile_framebuffer_start(this))
        IOLog("RAVYN-IOMFB boot display registration failed\n");
    return true;
}

void IOSurfaceRoot::free()
{
    if (graphicsPage)
        graphicsPage->release();
    IOService::free();
}

IOReturn IOSurfaceRoot::newUserClient(task_t task, void *security, UInt32 type,
                                     OSDictionary *properties, IOUserClient **handler)
{
    if (type)
        return kIOReturnUnsupported;
    auto client = OSTypeAlloc(IOSurfaceRavynUserClient);
    if (!client)
        return kIOReturnNoMemory;
    if (!client->initWithTask(task, security, type, properties) || !client->mapGraphicsPage(graphicsPage)) {
        client->release();
        return kIOReturnNoMemory;
    }
    if (!client->attach(this)) {
        client->release();
        return kIOReturnUnsupported;
    }
    if (!client->start(this)) {
        client->detach(this);
        client->release();
        return kIOReturnUnsupported;
    }
    *handler = client;
    return kIOReturnSuccess;
}


// A display may only retain a surface for which the calling task owns a live
// IOSurface mapping (including a mapping imported through a real Mach right).
bool ravyn_surface_copy_for_task(task_t task, uint32_t id, RavynSoftwareSurface &view)
{
    view = {};
    if (task != current_task() || !id || !surfaceRegistryLock)
        return false;
    IOLockLock(surfaceRegistryLock);
    for (auto mapping = surfaceRegistry; mapping; mapping = mapping->registryNext) {
        if (mapping->owner != task || mapping->surface->info.id != id)
            continue;
        auto surface = mapping->surface;
        surface->retain();
        __atomic_add_fetch(&surface->state->useCount, 1, __ATOMIC_RELEASE);
        view.object = surface;
        view.bytes = static_cast<const uint8_t *>(surface->pixels->getBytesNoCopy());
        view.length = surface->pixels->getLength();
        view.id = id;
        view.width = surface->info.width;
        view.height = surface->info.height;
        view.pitch = surface->info.bytesPerRow;
        view.bytesPerElement = surface->info.bytesPerElement;
        view.pixelFormat = surface->info.pixelFormat;
        break;
    }
    IOLockUnlock(surfaceRegistryLock);
    return view.object != nullptr;
}

void ravyn_surface_release(RavynSoftwareSurface &view)
{
    if (view.object) {
        auto surface = static_cast<RavynSurface *>(view.object);
        __atomic_sub_fetch(&surface->state->useCount, 1, __ATOMIC_RELEASE);
        surface->release();
    }
    view = {};
}

IOReturn ravyn_surface_copy_port(task_t task, const RavynSoftwareSurface &view, mach_port_name_t *name)
{
    if (task != current_task() || !view.object || !name)
        return kIOReturnBadArgument;
    auto surface = OSDynamicCast(RavynSurface, view.object);
    auto port = OSTypeAlloc(RavynSurfacePort);
    if (!surface || !port) {
        if (port)
            port->release();
        return kIOReturnNoMemory;
    }
    IOReturn ret = port->hold(surface) ?
        IOUserClient::copyPortNameForObjectInTask(task, port, name) : kIOReturnNoMemory;
    port->release();
    return ret;
}
