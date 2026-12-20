// ROCK 3A CPU build: the V3D WindowServer compositor back end (mfws) the Pi plug-in links is not
// part of this bundle. Each entry point answers "unavailable" exactly as the Pi back end does
// without its GPU, so MalumV3DMetal.m composites on its CPU paths; waits on work that was never
// queued succeed. AIR compute and render pipelines (mfcs/mfrp) are real here: the CPU back end
// in rock3a/cpu/mfcpu_*.c, with air2nir and air_stitch.
#include <stdarg.h>
#include "mfws.h"

extern int open(const char *path, int flags, ...);
extern int close(int fd);
extern long write(int fd, const void *buf, unsigned long n);
extern long long lseek(int fd, long long off, int whence);
extern int vsnprintf(char *out, unsigned long n, const char *fmt, va_list ap);

// --- mfws: WindowServer compositor on V3D ---
int mfws_enabled(void) { return 0; }
int mfws_clear(uint32_t conn, const struct mfws_surface *dst, const float rgba[4]) {
    (void)conn, (void)dst, (void)rgba;
    return 0;
}
int mfws_draw(uint32_t conn, const struct mfws_draw *d) {
    (void)conn, (void)d;
    return 0;
}
void mfws_flush(void) {}
void mfws_flush_for(const uint32_t *handles, unsigned n) { (void)handles, (void)n; }
int mfws_onepass(const struct mfws_surface *src, uint32_t bgra_handle, int (*rects)[4], int n) {
    (void)src, (void)bgra_handle, (void)rects, (void)n;
    return 0;
}
void mfws_onepass_forget(uint32_t bgra_handle) { (void)bgra_handle; }
void mfws_onepass_pair(const struct mfws_surface *src, const struct mfws_surface *bgra) { (void)src, (void)bgra; }
const char *mfws_stats(void) { return "V3D off (ROCK 3A CPU renderer)"; }
int mfws_submit_async(void) { return 0; }
uint64_t mfws_submit_nowait(void) { return 0; }
int mfws_wait_job(uint64_t seq) {
    (void)seq;
    return 1; // no job was ever submitted
}

// The CPU compositor's draw statistics (mfws_glue.inc) go to the ROCK diagnostics log,
// capped so a long WindowServer run cannot fill /private/tmp.
void mfws_log(const char *fmt, ...);
void mfws_log(const char *fmt, ...) {
    enum { kWrOnly = 0x1, kAppend = 0x8, kCreate = 0x200, kSeekEnd = 2, kCap = 1 << 20 };
    char line[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line - 1, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if (n > (int)sizeof line - 2) n = (int)sizeof line - 2;
    line[n++] = '\n';
    const int fd = open("/private/tmp/malum-rock3a-ws.log", kWrOnly | kAppend | kCreate, 0644);
    if (fd < 0) return;
    if (lseek(fd, 0, kSeekEnd) < kCap) (void)write(fd, line, (unsigned long)n);
    close(fd);
}
