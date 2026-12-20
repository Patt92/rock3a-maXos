#include <stdio.h>
#include <stdint.h>
#include <dlfcn.h>

/* Public CGL ABI; load the guest's real OpenGL framework without SDK stubs.
 * An empty attribute list permits the system's default renderer selection.
 * This reports a newly created context, not another application's context.
 */
int main(void)
{
    void *lib = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_NOW);
    if (!lib) { fprintf(stderr, "dlopen: %s\n", dlerror()); return 1; }
    int (*choose)(const int *, void **, int *) = dlsym(lib, "CGLChoosePixelFormat");
    int (*create)(void *, void *, void **) = dlsym(lib, "CGLCreateContext");
    int (*current)(void *) = dlsym(lib, "CGLSetCurrentContext");
    int (*destroy)(void *) = dlsym(lib, "CGLDestroyContext");
    int (*destroyFormat)(void *) = dlsym(lib, "CGLDestroyPixelFormat");
    const unsigned char *(*string)(unsigned) = dlsym(lib, "glGetString");
    if (!choose || !create || !current || !destroy || !destroyFormat || !string) {
        fprintf(stderr, "Required public CGL/OpenGL export missing\n"); return 2;
    }
    int attributes[] = {0}, count = 0;
    void *format = NULL, *context = NULL;
    int error = choose(attributes, &format, &count);
    printf("CGLChoosePixelFormat error=%d formats=%d\n", error, count);
    if (error || !format) return 3;
    error = create(format, NULL, &context);
    destroyFormat(format);
    printf("CGLCreateContext error=%d\n", error);
    if (error || !context) return 4;
    error = current(context);
    printf("CGLSetCurrentContext error=%d\n", error);
    if (!error) {
        const unsigned char *vendor = string(0x1f00);
        const unsigned char *renderer = string(0x1f01);
        const unsigned char *version = string(0x1f02);
        printf("GL_VENDOR=%s\nGL_RENDERER=%s\nGL_VERSION=%s\n",
            vendor ? (const char *)vendor : "(null)",
            renderer ? (const char *)renderer : "(null)",
            version ? (const char *)version : "(null)");
        if (!vendor || !renderer || !version) error = 5;
    }
    current(NULL);
    destroy(context);
    dlclose(lib);
    return error ? 5 : 0;
}
