#include <libkern/OSAtomic.h>

/* ARM64 replacement for the x86-only XNU IOSharedLock assembly entrypoints. */
Boolean OSSpinLockTry(volatile OSSpinLock *lock)
{
    SInt32 expected = 0;
    return __atomic_compare_exchange_n(lock, &expected, -1, 0,
        __ATOMIC_ACQUIRE, __ATOMIC_RELAXED);
}

void OSSpinLockUnlock(volatile OSSpinLock *lock)
{
    __atomic_store_n(lock, 0, __ATOMIC_RELEASE);
}
