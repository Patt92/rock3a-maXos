/* Query the genuine installed OpenGL implementation without a framebuffer open. */
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
typedef void *CGLPixelFormatObj;
typedef void *CGLContextObj;
typedef int32_t CGLError;
typedef CGLError (*choose_fn)(const int *, CGLPixelFormatObj *, int *);
typedef CGLError (*describe_fn)(CGLPixelFormatObj, int, int, int *);
typedef CGLError (*create_fn)(CGLPixelFormatObj, CGLContextObj, CGLContextObj *);
typedef CGLError (*current_fn)(CGLContextObj);
typedef CGLError (*destroy_fn)(void *);
typedef const unsigned char *(*string_fn)(unsigned int);
int main(void)
{
    alarm(20);
    setbuf(stdout, NULL);
    void *lib = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_NOW);
    if (!lib) { printf("OPENGL_DLOPEN_FAIL %s\n", dlerror()); return 1; }
    choose_fn choose = (choose_fn)dlsym(lib, "CGLChoosePixelFormat");
    describe_fn describe = (describe_fn)dlsym(lib, "CGLDescribePixelFormat");
    create_fn create = (create_fn)dlsym(lib, "CGLCreateContext");
    current_fn current = (current_fn)dlsym(lib, "CGLSetCurrentContext");
    destroy_fn destroy_context = (destroy_fn)dlsym(lib, "CGLDestroyContext");
    destroy_fn destroy_format = (destroy_fn)dlsym(lib, "CGLDestroyPixelFormat");
    string_fn string = (string_fn)dlsym(lib, "glGetString");
    if (!choose || !describe || !create || !current || !destroy_context || !destroy_format || !string) return 2;
    const int attributes[] = {0};
    CGLPixelFormatObj format = NULL;
    CGLContextObj context = NULL;
    int count = 0, accelerated = -1, renderer = -1;
    CGLError e = choose(attributes, &format, &count);
    printf("OPENGL_PIXEL_FORMAT error=%d count=%d\n", e, count);
    if (e || !format) return 3;
    CGLError a = describe(format, 0, 73, &accelerated); /* kCGLPFAAccelerated */
    CGLError r = describe(format, 0, 70, &renderer); /* kCGLPFARendererID */
    printf("OPENGL_FORMAT accelerated_error=%d accelerated=%d renderer_error=%d renderer=0x%x\n", a, accelerated, r, renderer);
    e = create(format, NULL, &context);
    printf("OPENGL_CREATE_CONTEXT error=%d\n", e);
    if (e || !context) { destroy_format(format); return 4; }
    e = current(context);
    printf("OPENGL_SET_CURRENT error=%d\n", e);
    int result = 5;
    if (!e) {
        const unsigned char *vendor = string(0x1f00), *name = string(0x1f01), *version = string(0x1f02);
        printf("OPENGL_VENDOR=%s\nOPENGL_RENDERER=%s\nOPENGL_VERSION=%s\n", vendor ? (const char *)vendor : "NULL", name ? (const char *)name : "NULL", version ? (const char *)version : "NULL");
        if (vendor && name && version) result = 0;
    }
    current(NULL);
    destroy_context(context);
    destroy_format(format);
    dlclose(lib);
    return result;
}
