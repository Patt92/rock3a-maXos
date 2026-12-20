/* ARM kernel C++ destructor registration. No allocation or successful no-ops. */
#include <stdint.h>
#include <stddef.h>
#ifndef RAVYN_CXA_CAPACITY
#define RAVYN_CXA_CAPACITY 8192
#endif
struct record { void (*fn)(void *); void *arg; void *dso; uint64_t order; };
static struct record records[RAVYN_CXA_CAPACITY];
static uint64_t sequence;
static unsigned lock_word;
static uintptr_t enter(void) {
    uintptr_t flags=0;
#if defined(__aarch64__)
    __asm__ volatile("mrs %0, daif\nmsr daifset, #15" : "=r"(flags) :: "memory");
#endif
    while (__atomic_exchange_n(&lock_word,1,__ATOMIC_ACQUIRE)) {
#if defined(__aarch64__)
        __asm__ volatile("yield" ::: "memory");
#endif
    }
    return flags;
}
static void leave(uintptr_t flags) {
    __atomic_store_n(&lock_word,0,__ATOMIC_RELEASE);
#if defined(__aarch64__)
    __asm__ volatile("msr daif, %0" :: "r"(flags) : "memory");
#else
    (void)flags;
#endif
}
int __cxa_atexit(void (*fn)(void *),void *arg,void *dso) {
    if (!fn) return -1;
    uintptr_t flags=enter();
    if (sequence==UINT64_MAX) { leave(flags); return -1; }
    for (size_t i=0;i<RAVYN_CXA_CAPACITY;i++) if (!records[i].fn) {
        records[i]=(struct record){fn,arg,dso,++sequence};
        leave(flags); return 0;
    }
    leave(flags); return -1;
}
static void finalize(void *dso,uintptr_t begin,uintptr_t end,int by_range) {
    for (;;) {
        uintptr_t flags=enter(); size_t selected=RAVYN_CXA_CAPACITY; uint64_t newest=0;
        for (size_t i=0;i<RAVYN_CXA_CAPACITY;i++) {
            struct record *r=&records[i]; uintptr_t pc=(uintptr_t)r->fn;
            int match=by_range ? pc>=begin && pc<end : !dso || r->dso==dso;
            if (r->fn && match && r->order>newest) { newest=r->order; selected=i; }
        }
        if (selected==RAVYN_CXA_CAPACITY) { leave(flags); return; }
        struct record r=records[selected]; records[selected].fn=NULL;
        leave(flags); r.fn(r.arg); /* Callback can register or finalize recursively. */
    }
}
void __cxa_finalize(void *dso) { finalize(dso,0,0,0); }
void ravyn_cxa_finalize_range(uintptr_t begin,uintptr_t end) {
    if (begin<end) finalize(NULL,begin,end,1);
}
