#include <stdio.h>
#include <dlfcn.h>

/* Public CGL ABI. Attribute values are also present in ravynOS's
 * Frameworks/OpenGL/include/CGLTypes.h. Load Apple's actual guest framework;
 * do not link or substitute ravynOS's OpenGL implementation.
 */
struct test_case { const char *name; const int *attributes; };

int main(void)
{
    void *lib = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_NOW);
    if (!lib) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    int (*choose)(const int *, void **, int *) = dlsym(lib, "CGLChoosePixelFormat");
    int (*create)(void *, void *, void **) = dlsym(lib, "CGLCreateContext");
    int (*current)(void *) = dlsym(lib, "CGLSetCurrentContext");
    int (*destroy)(void *) = dlsym(lib, "CGLDestroyContext");
    int (*destroy_format)(void *) = dlsym(lib, "CGLDestroyPixelFormat");
    const char *(*error_string)(int) = dlsym(lib, "CGLErrorString");
    const unsigned char *(*get_string)(unsigned) = dlsym(lib, "glGetString");
    void (*clear_color)(float, float, float, float) = dlsym(lib, "glClearColor");
    void (*clear)(unsigned) = dlsym(lib, "glClear");
    void (*read_pixels)(int, int, int, int, unsigned, unsigned, void *) = dlsym(lib, "glReadPixels");
    unsigned (*get_error)(void) = dlsym(lib, "glGetError");
    void (*gen_textures)(int, unsigned *) = dlsym(lib, "glGenTextures");
    void (*bind_texture)(unsigned, unsigned) = dlsym(lib, "glBindTexture");
    void (*texture_image)(unsigned, int, int, int, int, int, unsigned, unsigned, const void *) = dlsym(lib, "glTexImage2D");
    void (*delete_textures)(int, const unsigned *) = dlsym(lib, "glDeleteTextures");
    void (*gen_fbos)(int, unsigned *) = dlsym(lib, "glGenFramebuffersEXT");
    void (*bind_fbo)(unsigned, unsigned) = dlsym(lib, "glBindFramebufferEXT");
    void (*attach_texture)(unsigned, unsigned, unsigned, unsigned, int) = dlsym(lib, "glFramebufferTexture2DEXT");
    unsigned (*check_fbo)(unsigned) = dlsym(lib, "glCheckFramebufferStatusEXT");
    void (*delete_fbos)(int, const unsigned *) = dlsym(lib, "glDeleteFramebuffersEXT");
    if (!choose || !create || !current || !destroy || !destroy_format ||
        !error_string || !get_string || !clear_color || !clear ||
        !read_pixels || !get_error) {
        fprintf(stderr, "Missing required public export\n"); return 2;
    }
    const int defaults[] = {0};
    const int window[] = {5, 8, 24, 11, 8, 12, 24, 80, 96, 0};
    const int accelerated[] = {73, 0};
    /* Exact attribute list in VideoLAN VLC 3.0.24's CAOpenGLLayer backend. */
    const int vlc_layer[] = {96, 5, 73, 72, 8, 24, 11, 8, 12, 24, 0};
    const struct test_case cases[] = {
        {"default", defaults}, {"window_software_allowed", window},
        {"accelerated_required", accelerated}, {"vlc_caopengllayer", vlc_layer}
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        void *format = NULL, *context = NULL;
        int count = 0;
        int error = choose(cases[i].attributes, &format, &count);
        printf("CASE=%s choose=%d formats=%d format_present=%d detail=%s\n",
               cases[i].name, error, count, format != NULL, error_string(error));
        if (error || !format) continue;
        error = create(format, NULL, &context);
        destroy_format(format);
        printf("CASE=%s create=%d context_present=%d detail=%s\n",
               cases[i].name, error, context != NULL, error_string(error));
        if (error || !context) continue;
        error = current(context);
        printf("CASE=%s current=%d\n", cases[i].name, error);
        if (!error) {
            const unsigned char *renderer = get_string(0x1f01);
            printf("CASE=%s renderer=%s\n", cases[i].name,
                   renderer ? (const char *)renderer : "(null)");
            unsigned char pixel[4] = {0};
            if (gen_textures && bind_texture && texture_image && delete_textures &&
                gen_fbos && bind_fbo && attach_texture && check_fbo && delete_fbos) {
                for (unsigned drain = 0; drain < 16 && get_error(); ++drain) { }
                unsigned texture = 0, fbo = 0;
                gen_textures(1, &texture);
                bind_texture(0x0de1, texture); /* GL_TEXTURE_2D */
                texture_image(0x0de1, 0, 0x8058, 4, 4, 0, 0x1908, 0x1401, NULL);
                gen_fbos(1, &fbo);
                bind_fbo(0x8d40, fbo); /* GL_FRAMEBUFFER_EXT */
                attach_texture(0x8d40, 0x8ce0, 0x0de1, texture, 0);
                unsigned status = check_fbo(0x8d40);
                printf("CASE=%s fbo_status=0x%x complete=%d\n",
                       cases[i].name, status, status == 0x8cd5);
                if (status == 0x8cd5) {
                    clear_color(1.f, 0.f, 0.f, 1.f);
                    clear(0x4000); /* GL_COLOR_BUFFER_BIT */
                    read_pixels(0, 0, 1, 1, 0x1908, 0x1401, pixel);
                }
                unsigned gl_error = get_error();
                printf("CASE=%s read_rgba=%u,%u,%u,%u gl_error=%u red_pixel=%d\n",
                       cases[i].name, pixel[0], pixel[1], pixel[2], pixel[3],
                       gl_error, !gl_error && pixel[0] == 255 && pixel[1] == 0 &&
                       pixel[2] == 0 && pixel[3] == 255);
                bind_fbo(0x8d40, 0);
                delete_fbos(1, &fbo);
                bind_texture(0x0de1, 0);
                delete_textures(1, &texture);
            } else {
                printf("CASE=%s fbo_test=missing_public_exports\n", cases[i].name);
            }
        }
        current(NULL);
        destroy(context);
    }
    dlclose(lib);
    /* Zero means the diagnostic completed, not that every context succeeded. */
    return 0;
}
