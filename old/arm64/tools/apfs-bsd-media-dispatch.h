// Translate calls from the source-built BSD media client to Big Sur's
// APFS-owned IOMedia subclasses. Ordinary disks use the native vtable.
#include "apfs-registry-dispatch.h"

static bool
apfsMediaIsWhole(const IOMedia *media)
{
    auto method = apfsIOKitMethod<bool (*)(const IOMedia *)>(media, 0x960);
    return method ? method(media) : media->isWhole();
}

static const char *
apfsRegistryLocation(const IORegistryEntry *entry)
{
    using Method = const char *(*)(const IORegistryEntry *, const IORegistryPlane *);
    auto method = apfsIOKitMethod<Method>(entry, 0x3d8);
    return method ? method(entry, nullptr) : entry->getLocation();
}

static const char *
apfsRegistryName(const IORegistryEntry *entry)
{
    using Method = const char *(*)(const IORegistryEntry *, const IORegistryPlane *);
    auto method = apfsIOKitMethod<Method>(entry, 0x3a8);
    return method ? method(entry, nullptr) : entry->getName();
}

static bool
apfsSetBSDProperty(IOMedia *media, const char *key, const char *value)
{
    using Method = bool (*)(IOMedia *, const char *, const char *);
    auto method = apfsIOKitMethod<Method>(media, 0x290);
    return method ? method(media, key, value) : media->setProperty(key, value);
}

static bool
apfsSetBSDProperty(IOMedia *media, const char *key, UInt64 value, unsigned bits)
{
    using Method = bool (*)(IOMedia *, const char *, UInt64, unsigned);
    auto method = apfsIOKitMethod<Method>(media, 0x2a0);
    return method ? method(media, key, value, bits) : media->setProperty(key, value, bits);
}

static UInt64
apfsMediaBlockSize(const IOMedia *media)
{
    auto method = apfsIOKitMethod<UInt64 (*)(const IOMedia *)>(media, 0x938);
    return method ? method(media) : media->getPreferredBlockSize();
}

static UInt64
apfsMediaSize(const IOMedia *media)
{
    auto method = apfsIOKitMethod<UInt64 (*)(const IOMedia *)>(media, 0x940);
    return method ? method(media) : media->getSize();
}

static bool
apfsMediaIsFormatted(const IOMedia *media)
{
    auto method = apfsIOKitMethod<bool (*)(const IOMedia *)>(media, 0x958);
    return method ? method(media) : media->isFormatted();
}

static bool
apfsMediaIsWritable(const IOMedia *media)
{
    auto method = apfsIOKitMethod<bool (*)(const IOMedia *)>(media, 0x968);
    return method ? method(media) : media->isWritable();
}

static const char *
apfsMediaGetContentHint(const IOMedia *media)
{
    auto method = apfsIOKitMethod<const char *(*)(const IOMedia *)>(media, 0x978);
    return method ? method(media) : media->getContentHint();
}

static OSObject *
apfsMediaProperty(const IOMedia *media, const char *key, const IORegistryPlane *plane)
{
    using Method = OSObject *(*)(const IOMedia *, const char *, const IORegistryPlane *, IOOptionBits);
    auto method = apfsIOKitMethod<Method>(media, 0x2f0);
    return method ? method(media, key, plane, 0) : media->getProperty(key, plane);
}

static OSObject *
apfsMediaProperty(const IORegistryEntry *media, const char *key)
{
    return registryGetProperty(media, key, 0x2d8);
}

static bool
apfsMediaOpen(IOStorage *media, IOService *client, IOOptionBits options, IOStorageAccess access)
{
    using Method = bool (*)(IOStorage *, IOService *, IOOptionBits, IOStorageAccess);
    auto method = apfsIOKitMethod<Method>(media, 0x880);
    return method ? method(media, client, options, access) : media->open(client, options, access);
}

static void
apfsMediaClose(IOStorage *media, IOService *client, IOOptionBits options = 0)
{
    using Method = void (*)(IOStorage *, IOService *, IOOptionBits);
    auto method = apfsIOKitMethod<Method>(media, 0x608);
    if (method) {
        method(media, client, options);
    } else {
        media->close(client, options);
    }
}

static bool
apfsMediaSetOpen(IOMedia *media, bool open)
{
    using Method = bool (*)(IOMedia *, const char *, bool);
    auto method = apfsIOKitMethod<Method>(media, 0x298);
    return method ? method(media, kIOMediaOpenKey, open) : media->setProperty(kIOMediaOpenKey, open);
}

static void
apfsMediaRead(IOStorage *media, IOService *client, UInt64 offset,
    IOMemoryDescriptor *buffer, IOStorageAttributes *attributes, IOStorageCompletion *completion)
{
    using Method = void (*)(IOStorage *, IOService *, UInt64, IOMemoryDescriptor *,
        IOStorageAttributes *, IOStorageCompletion *);
    auto method = apfsIOKitMethod<Method>(media, 0x8a0);
    if (method) {
        method(media, client, offset, buffer, attributes, completion);
    } else {
        media->read(client, offset, buffer, attributes, completion);
    }
}

static IOReturn
apfsMediaRead(IOStorage *media, IOService *client, UInt64 offset,
    IOMemoryDescriptor *buffer, IOStorageAttributes *attributes, UInt64 *byteCount)
{
    using Method = IOReturn (*)(IOStorage *, IOService *, UInt64, IOMemoryDescriptor *,
        IOStorageAttributes *, UInt64 *);
    auto method = apfsIOKitMethod<Method>(media, 0x888);
    return method ? method(media, client, offset, buffer, attributes, byteCount)
                  : media->read(client, offset, buffer, attributes, byteCount);
}

static void
apfsMediaWrite(IOStorage *media, IOService *client, UInt64 offset,
    IOMemoryDescriptor *buffer, IOStorageAttributes *attributes, IOStorageCompletion *completion)
{
    using Method = void (*)(IOStorage *, IOService *, UInt64, IOMemoryDescriptor *,
        IOStorageAttributes *, IOStorageCompletion *);
    auto method = apfsIOKitMethod<Method>(media, 0x8a8);
    if (method) {
        method(media, client, offset, buffer, attributes, completion);
    } else {
        media->write(client, offset, buffer, attributes, completion);
    }
}

static IOReturn
apfsMediaWrite(IOStorage *media, IOService *client, UInt64 offset,
    IOMemoryDescriptor *buffer, IOStorageAttributes *attributes, UInt64 *byteCount)
{
    using Method = IOReturn (*)(IOStorage *, IOService *, UInt64, IOMemoryDescriptor *,
        IOStorageAttributes *, UInt64 *);
    auto method = apfsIOKitMethod<Method>(media, 0x890);
    return method ? method(media, client, offset, buffer, attributes, byteCount)
                  : media->write(client, offset, buffer, attributes, byteCount);
}

static IOReturn
apfsMediaSynchronize(IOStorage *media, IOService *client, UInt64 offset, UInt64 length,
    IOStorageSynchronizeOptions options = 0)
{
    using Method = IOReturn (*)(IOStorage *, IOService *, UInt64, UInt64, IOStorageSynchronizeOptions);
    auto method = apfsIOKitMethod<Method>(media, 0x8e0);
    return method ? method(media, client, offset, length, options)
                  : media->synchronize(client, offset, length, options);
}

static int
apfsMediaErrno(IOStorage *media, IOReturn status)
{
    auto method = apfsIOKitMethod<int (*)(IOStorage *, IOReturn)>(media, 0x7b8);
    return method ? method(media, status) : media->errnoFromReturn(status);
}
