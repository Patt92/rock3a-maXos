/* Exercise the original Quartz event-posting path in the private Recovery VM. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

extern int printf(const char *, ...);
extern void setbuf(void *, char *);
extern void *__stdoutp;
extern void *dlopen(const char *, int);
extern void *dlsym(void *, const char *);
extern const char *dlerror(void);
extern long strtol(const char *, char **, int);
extern int strcmp(const char *, const char *);
extern int usleep(unsigned);

typedef struct {
    double x;
    double y;
} Point;

static bool coordinate(const char *text, long *value)
{
    char *end;
    *value = strtol(text, &end, 10);
    return end != text && *end == '\0' && *value >= 0 && *value < 8192;
}

int main(int argc, char **argv)
{
    setbuf(__stdoutp, NULL);
    bool click = argc == 4 && strcmp(argv[1], "click") == 0;
    bool move = argc == 4 && strcmp(argv[1], "move") == 0;
    long x, y;
    if ((!click && !move) || !coordinate(argv[2], &x) || !coordinate(argv[3], &y)) {
        printf("usage: ravyn-pointer-probe move|click x y\n");
        return 2;
    }
    void *cg = dlopen("/System/Library/Frameworks/CoreGraphics.framework/Versions/A/CoreGraphics", 2);
    void *cf = dlopen("/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation", 2);
    if (!cg || !cf) {
        printf("RVN_POINTER_DLERROR %s\n", dlerror());
        return 2;
    }
    bool (*preflight)(void) = dlsym(cg, "CGPreflightPostEventAccess");
    void *(*create_mouse)(void *, uint32_t, Point, uint32_t) = dlsym(cg, "CGEventCreateMouseEvent");
    void (*post)(uint32_t, void *) = dlsym(cg, "CGEventPost");
    void *(*current)(void *) = dlsym(cg, "CGEventCreate");
    Point (*location)(void *) = dlsym(cg, "CGEventGetLocation");
    void (*release)(void *) = dlsym(cf, "CFRelease");
    if (!preflight || !create_mouse || !post || !current || !location || !release) {
        printf("RVN_POINTER_SYMBOL_ERROR %s\n", dlerror());
        return 2;
    }
    bool allowed = preflight();
    printf("RVN_POINTER_ACCESS allowed=%u\n", allowed);
    if (!allowed)
        return 3;
    Point target = {(double)x, (double)y};
    /* CGEventType 5 is motion, 1 is left down and 2 is left up. */
    const uint32_t types[] = {5, 1, 2};
    unsigned count = click ? 3 : 1;
    for (unsigned i = 0; i < count; ++i) {
        void *event = create_mouse(NULL, types[i], target, 0);
        if (!event) {
            printf("RVN_POINTER_CREATE_ERROR type=%u\n", types[i]);
            return 4;
        }
        post(0, event);
        release(event);
        usleep(150000);
    }
    void *event = current(NULL);
    if (!event)
        return 4;
    Point observed = location(event);
    release(event);
    printf("RVN_POINTER_POSTED action=%s target=%ld,%ld observed=%.1f,%.1f\n",
           argv[1], x, y, observed.x, observed.y);
    return 0;
}
