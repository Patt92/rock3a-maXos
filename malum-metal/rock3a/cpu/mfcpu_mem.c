/* mfcpu_mem.c - host memory behind the mfcs handle / GPU-address interface (CPU back end).
 *
 * The plug-in describes buffers, textures and attachments to its back end by a buffer-object
 * handle, a 32-bit GPU address of the object's byte 0 and an offset (mfcs.h). On the ROCK 3A
 * the "buffer objects" are the plug-in's own host allocations and IOSurface mappings: each is
 * registered here once, which hands out a handle and a range of a 32-bit pseudo address space
 * (64 KiB granules), and the CPU back end turns handle + offset back into a host pointer. Nothing
 * is copied and nothing needs synchronising: the CPU reads and writes the memory in place. */
#include "mfcpu_mem.h"

#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#ifdef MFCPU_WITH_MALI
#include "mfmali.h"
#endif

#define GRANULE_SHIFT 16u
#define GRANULES (1u << (32u - GRANULE_SHIFT))
#define MAX_HANDLES (1u << 20)

struct entry {
    uint8_t *host;
    uint64_t length;
    uint32_t va, granules;
};

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct entry *table;   /* by handle (0 unused) */
static uint32_t table_cap, free_handle_hint = 1;
static uint8_t *granule_used; /* the pseudo address space; granule 0 is never handed out */
static uint32_t granule_hint = 1;

static bool ensure(void) {
    if (!granule_used) {
        granule_used = calloc(GRANULES, 1);
        if (!granule_used) return false;
        granule_used[0] = 1;
    }
    return true;
}

static uint32_t alloc_va(uint32_t granules) {
    for (int pass = 0; pass < 2; pass++) {
        uint32_t run = 0;
        for (uint32_t g = pass ? 1 : granule_hint; g < GRANULES; g++) {
            run = granule_used[g] ? 0 : run + 1;
            if (run == granules) {
                const uint32_t first = g + 1 - granules;
                memset(granule_used + first, 1, granules);
                granule_hint = g + 1;
                return first << GRANULE_SHIFT;
            }
        }
    }
    return 0;
}

uint32_t mfcpu_mem_register(void *host, uint64_t length, uint32_t *va) {
    if (!host || !length || length > (1ull << 31)) return 0;
    pthread_mutex_lock(&lock);
    uint32_t handle = 0;
    if (ensure()) {
        for (uint32_t h = free_handle_hint; h < table_cap; h++)
            if (!table[h].host) {
                handle = h;
                break;
            }
        if (!handle && table_cap < MAX_HANDLES) {
            const uint32_t cap = table_cap ? table_cap * 2 : 1024;
            struct entry *t = realloc(table, cap * sizeof(*t));
            if (t) {
                memset(t + table_cap, 0, (cap - table_cap) * sizeof(*t));
                handle = table_cap ? table_cap : 1;
                table = t;
                table_cap = cap;
            }
        }
        if (handle) {
            const uint32_t granules = (uint32_t)((length + (1u << GRANULE_SHIFT) - 1) >> GRANULE_SHIFT);
            const uint32_t base = alloc_va(granules);
            if (base) {
                table[handle] = (struct entry){(uint8_t *)host, length, base, granules};
                free_handle_hint = handle + 1;
                if (va) *va = base;
            } else {
                handle = 0;
            }
        }
    }
    pthread_mutex_unlock(&lock);
    return handle;
}

void mfcpu_mem_unregister(uint32_t handle) {
#ifdef MFCPU_WITH_MALI
    mfmali_dev_forget(handle); /* the GPU's import wires the pages: released before the memory goes */
#endif
    pthread_mutex_lock(&lock);
    if (handle && handle < table_cap && table[handle].host) {
        memset(granule_used + (table[handle].va >> GRANULE_SHIFT), 0, table[handle].granules);
        if ((table[handle].va >> GRANULE_SHIFT) < granule_hint) granule_hint = table[handle].va >> GRANULE_SHIFT;
        memset(&table[handle], 0, sizeof(table[handle]));
        if (handle < free_handle_hint) free_handle_hint = handle;
    }
    pthread_mutex_unlock(&lock);
}

uint8_t *mfcpu_mem_host(uint32_t handle, uint64_t offset, uint64_t need, uint64_t *avail) {
    uint8_t *p = NULL;
    pthread_mutex_lock(&lock);
    if (handle && handle < table_cap && table[handle].host && offset <= table[handle].length &&
        need <= table[handle].length - offset) {
        p = table[handle].host + offset;
        if (avail) *avail = table[handle].length - offset;
    }
    pthread_mutex_unlock(&lock);
    return p;
}
