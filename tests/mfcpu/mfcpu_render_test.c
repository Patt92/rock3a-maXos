/* mfcpu_render_test - end-to-end check of the CPU back end's render path with macOS shaders.
 *
 * RenderBox's plane__vertex (a quad from an affine transform in buffer 0) and plane_color_fragment
 * (a half4 colour at byte 28 of buffer 0) draw a rectangle into a BGRA8 target through mfrp_*,
 * exactly as the plug-in calls it: opaque, then premultiplied 50% over the clear colour, then in a
 * 4x multisampled pass with a resolve. Every pixel is checked.
 *
 * usage: mfcpu_render_test AIRDIR   (AIRDIR = build/mfcpu/air/renderbox) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "mfcpu_mem.h"
#include "mfcs.h"

#define W 64
#define H 48

static void *slurp(const char *dir, const char *name, size_t *size) {
    char path[1024];
    snprintf(path, sizeof(path), "%s/%s.bc", dir, name);
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    void *p = malloc(*size);
    if (p && fread(p, 1, *size, f) != *size) p = NULL;
    fclose(f);
    return p;
}

static uint16_t half(float f) {
    _Float16 h = (_Float16)f;
    uint16_t v;
    memcpy(&v, &h, 2);
    return v;
}

static int failures;
static void check(int ok, const char *what) {
    printf("%s %s\n", ok ? "PASS" : "FAIL", what);
    failures += !ok;
}

/* the rectangle x in [16, 48), y in [12, 36) is 'in'; returns the pixels that differ from in/out */
static int count_bad(const uint8_t *img, uint32_t pitch, const uint8_t in[4], const uint8_t out[4], int tol) {
    int bad = 0;
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) {
            const uint8_t *p = img + y * pitch + x * 4;
            const uint8_t *want = x >= 16 && x < 48 && y >= 12 && y < 36 ? in : out;
            for (int c = 0; c < 4; c++)
                if (abs((int)p[c] - (int)want[c]) > tol) {
                    if (bad < 4) printf("  (%d,%d) %02x%02x%02x%02x want %02x%02x%02x%02x\n", x, y, p[0], p[1], p[2], p[3],
                                        want[0], want[1], want[2], want[3]);
                    bad++;
                    break;
                }
        }
    return bad;
}

/* mfcpu_render.h: where a triangle draw's pixels can lie (the Mali path bounds its passes with it) */
bool mfcpu_draw_extent(const struct mfrp_pass *pass, const struct mfrp_draw_state *st, const struct mfrp_draw *dr,
                       uint32_t r[4]);
static uint32_t rect_extent[4];
static int rect_extent_known, point_extent_known, empty_extent_ok;

static int draw_rect(struct mfrp_pipeline *pl, uint32_t samples, uint32_t handle, uint32_t pitch, uint32_t rhandle,
                     const float color[4], char *err) {
    struct mfrp_pass_desc pd;
    memset(&pd, 0, sizeof(pd));
    pd.width = W;
    pd.height = H;
    pd.samples = samples;
    pd.color[0] = (struct mfrp_attachment){.pixel_format = 80, .handle = handle, .width = W, .height = H,
                                           .pitch = pitch, .load = 2, .store = 1, .clear = {0, 0, 1, 1}};
    if (rhandle) {
        pd.color[0].resolve_handle = rhandle;
        pd.color[0].resolve_pitch = W * 4;
        pd.color[0].resolve = 1;
    }
    struct mfrp_pass *pass = mfrp_pass_begin(&pd, err, 256);
    if (!pass) return 0;
    static struct mfrp_draw_state st;
    memset(&st, 0, sizeof(st));
    st.pipeline = pl;
    static const float transform[7] = {1, 0, 0, 1, -0.5f, -0.5f, 0};
    st.vs.buffers[0].bytes = transform;
    st.vs.buffers[0].bytes_len = sizeof(transform);
    static uint8_t frag[36];
    for (int c = 0; c < 4; c++) {
        const uint16_t h = half(color[c]);
        memcpy(frag + 28 + 2 * c, &h, 2);
    }
    st.fs.buffers[0].bytes = frag;
    st.fs.buffers[0].bytes_len = sizeof(frag);
    const double vp[6] = {0, 0, W, H, 0, 1};
    memcpy(st.viewport, vp, sizeof(vp));
    st.depth_compare = 7;
    static const uint16_t idx[6] = {0, 1, 2, 0, 2, 3};
    struct mfrp_draw dr;
    memset(&dr, 0, sizeof(dr));
    dr.primitive = 3;
    dr.vertex_count = 6;
    dr.instance_count = 1;
    dr.indexed = 1;
    dr.index.bytes = idx;
    dr.index.bytes_len = sizeof(idx);
    rect_extent_known = mfcpu_draw_extent(pass, &st, &dr, rect_extent);
    struct mfrp_draw other = dr;
    uint32_t r[4] = {1, 1, 1, 1};
    other.primitive = 0; /* points: their size is not in the positions */
    point_extent_known = mfcpu_draw_extent(pass, &st, &other, r);
    other = dr;
    other.vertex_count = 0;
    empty_extent_ok = mfcpu_draw_extent(pass, &st, &other, r) && !r[0] && !r[1] && !r[2] && !r[3];
    if (!mfrp_draw(pass, &st, &dr, err, 256)) {
        mfrp_pass_abort(pass);
        return 0;
    }
    uint64_t us = 0;
    return mfrp_pass_end(pass, &us, err, 256);
}

/* SkyLight's SimpleVertex (position and texture coordinate from a vertex descriptor, a 4x4
 * transform in buffer 1, columns x, y and translation) and SimpleTextureFragment: the texture's left texel red, its right one
 * green, sampled nearest over the rectangle - vertex fetch, varyings, texture and sampler.
 * The draw runs when the pass ends, as on a GPU: the vertex buffer (registered memory, as the
 * plug-in's buffer mirrors) is only filled after mfrp_draw, the setBytes transform is overwritten
 * after mfrp_draw (the draw keeps its copy) and the pipeline is released before the pass ends. */
static void textured(const char *airdir, char *err) {
    char dir[1024];
    snprintf(dir, sizeof(dir), "%s/../skylight", airdir);
    size_t vs_size = 0, fs_size = 0;
    void *vs = slurp(dir, "SimpleVertex", &vs_size), *fs = slurp(dir, "SimpleTextureFragment", &fs_size);
    if (!vs || !fs) {
        check(0, "SimpleVertex / SimpleTextureFragment found");
        return;
    }
    struct mfrp_pipeline_desc d;
    memset(&d, 0, sizeof(d));
    d.vs_bitcode = vs;
    d.vs_size = vs_size;
    d.vs_name = "SimpleVertex";
    d.fs_bitcode = fs;
    d.fs_size = fs_size;
    d.fs_name = "SimpleTextureFragment";
    d.rasterization_enabled = 1;
    d.has_vertex_desc = 1;
    d.attr[0] = (struct mfrp_vertex_attr){.format = 29, .buffer = 0, .offset = 0}; /* float2 */
    d.attr[1] = (struct mfrp_vertex_attr){.format = 29, .buffer = 0, .offset = 8};
    d.layout[0] = (struct mfrp_vertex_layout){.stride = 16, .step_function = 1, .step_rate = 1};
    d.color[0] = (struct mfrp_color_desc){.pixel_format = 80, .write_mask = 15};
    struct mfrp_pipeline *pl = mfrp_pipeline_create(&d, err, 256);
    check(pl != NULL, "pipeline SimpleVertex / SimpleTextureFragment");
    if (!pl) {
        printf("  %s\n", err);
        return;
    }
    uint8_t *img = calloc(W * H, 4);
    static uint8_t texels[8] = {0, 0, 255, 255, 0, 255, 0, 255}; /* BGRA: red, green */
    uint32_t va = 0, h_img = mfcpu_mem_register(img, W * H * 4, &va), h_tex = mfcpu_mem_register(texels, 8, &va);
    struct mfrp_pass_desc pd;
    memset(&pd, 0, sizeof(pd));
    pd.width = W;
    pd.height = H;
    pd.color[0] = (struct mfrp_attachment){.pixel_format = 80, .handle = h_img, .width = W, .height = H,
                                           .pitch = W * 4, .load = 2, .store = 1, .clear = {0, 0, 1, 1}};
    struct mfrp_pass *pass = mfrp_pass_begin(&pd, err, 256);
    static struct mfrp_draw_state st;
    memset(&st, 0, sizeof(st));
    st.pipeline = pl;
    /* the rectangle's corners (NDC) with their texture coordinates */
    static const float verts[16] = {-0.5f, 0.5f, 0, 0, 0.5f, 0.5f, 1, 0, 0.5f, -0.5f, 1, 1, -0.5f, -0.5f, 0, 1};
    static float m[16] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1}; /* float4x4: x, y, -, translation */
    float *vbuf = calloc(16, sizeof(float));
    const uint32_t h_vb = mfcpu_mem_register(vbuf, 16 * sizeof(float), &va);
    st.vs.buffers[0] = (struct mfcs_buffer){.handle = h_vb, .va = va};
    st.vs.buffers[1].bytes = m;
    st.vs.buffers[1].bytes_len = sizeof(m);
    st.fs.textures[0] = (struct mfcs_texture){.handle = h_tex, .width = 2, .height = 1, .pitch = 8,
                                              .pixel_format = 80, .levels = 1};
    st.fs.samplers[0] = (struct mfcs_sampler){.valid = 1, .normalized = 1};
    const double vp[6] = {0, 0, W, H, 0, 1};
    memcpy(st.viewport, vp, sizeof(vp));
    st.depth_compare = 7;
    static const uint16_t idx[6] = {0, 1, 2, 0, 2, 3};
    struct mfrp_draw dr = {.primitive = 3, .vertex_count = 6, .instance_count = 1, .indexed = 1};
    dr.index.bytes = idx;
    dr.index.bytes_len = sizeof(idx);
    int ok = pass && mfrp_draw(pass, &st, &dr, err, 256);
    memcpy(vbuf, verts, sizeof(verts)); /* the mirror upload at the end of the pass */
    memset(m, 0, sizeof(m));            /* the caller's setBytes memory is reused */
    mfrp_pipeline_destroy(pl);          /* the recorded draw holds its own reference */
    uint64_t us;
    ok = ok && mfrp_pass_end(pass, &us, err, 256);
    check(ok, "textured draw, run when the pass ends");
    if (!ok) printf("  %s\n", err);
    static const uint8_t blue[4] = {255, 0, 0, 255}, red[4] = {0, 0, 255, 255}, green[4] = {0, 255, 0, 255};
    int bad = 0;
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) {
            const uint8_t *want = x >= 16 && x < 48 && y >= 12 && y < 36 ? (x < 32 ? red : green) : blue;
            if (memcmp(img + (y * W + x) * 4, want, 4)) {
                if (bad < 4) printf("  (%d,%d) %02x%02x%02x%02x\n", x, y, img[(y * W + x) * 4], img[(y * W + x) * 4 + 1],
                                    img[(y * W + x) * 4 + 2], img[(y * W + x) * 4 + 3]);
                bad++;
            }
        }
    check(bad == 0, "texture sampled through the varying: red left, green right");
    mfcpu_mem_unregister(h_vb);
    mfcpu_mem_unregister(h_tex);
    mfcpu_mem_unregister(h_img);
    free(vbuf);
    free(img);
}

/* Every RenderBox fragment function with the vertex function of the longest common name prefix,
 * drawn over the whole target with zeroed buffers: pipelines translate and draws run without a
 * CPU fault (values are not checked). */
static void smoke_all(const char *dir) {
    char cmd[1200];
    snprintf(cmd, sizeof(cmd), "ls '%s' | grep '\\.bc$' | sed 's/\\.bc$//'", dir);
    FILE *ls = popen(cmd, "r");
    char names[512][128];
    int n = 0;
    while (ls && n < 512 && fgets(names[n], sizeof(names[n]), ls)) {
        names[n][strcspn(names[n], "\n")] = 0;
        n++;
    }
    if (ls) pclose(ls);
    static uint8_t zeros[65536];
    uint8_t *img = calloc(W * H, 8);
    uint32_t va = 0, h_img = mfcpu_mem_register(img, W * H * 8, &va);
    int pairs = 0, made = 0, drawn = 0, linked = 0;
    for (int f = 0; f < n; f++) {
        const char *fn = names[f];
        const size_t l = strlen(fn);
        if (l < 9 || strcmp(fn + l - 9, "_fragment")) continue;
        int best = -1;
        size_t best_len = 0;
        for (int v = 0; v < n; v++) {
            const size_t lv = strlen(names[v]);
            if (lv < 7 || strcmp(names[v] + lv - 7, "_vertex")) continue;
            size_t k = 0;
            while (fn[k] && fn[k] == names[v][k])
                k++;
            if (k > best_len) {
                best_len = k;
                best = v;
            }
        }
        if (best < 0) continue;
        pairs++;
        size_t vs_size, fs_size;
        void *vs = slurp(dir, names[best], &vs_size), *fs = slurp(dir, fn, &fs_size);
        struct mfrp_pipeline_desc d;
        memset(&d, 0, sizeof(d));
        d.vs_bitcode = vs;
        d.vs_size = vs_size;
        d.vs_name = names[best];
        d.fs_bitcode = fs;
        d.fs_size = fs_size;
        d.fs_name = fn;
        d.rasterization_enabled = 1;
        d.color[0] = (struct mfrp_color_desc){.pixel_format = 115, .write_mask = 15}; /* RGBA16Float */
        char err[256] = "";
        struct mfrp_pipeline *pl = mfrp_pipeline_create(&d, err, sizeof(err));
        if (!pl) {
            if (strstr(err, "custom_fn")) linked++;
            else printf("  pipeline %s + %s: %s\n", names[best], fn, err);
            free(vs);
            free(fs);
            continue;
        }
        made++;
        struct mfrp_pass_desc pd;
        memset(&pd, 0, sizeof(pd));
        pd.width = W;
        pd.height = H;
        pd.color[0] = (struct mfrp_attachment){.pixel_format = 115, .handle = h_img, .width = W, .height = H,
                                               .pitch = W * 8, .load = 2, .store = 1};
        struct mfrp_pass *pass = mfrp_pass_begin(&pd, err, sizeof(err));
        static struct mfrp_draw_state st;
        memset(&st, 0, sizeof(st));
        st.pipeline = pl;
        for (int b = 0; b < MFCS_MAX_BUFFERS; b++) {
            st.vs.buffers[b].bytes = st.fs.buffers[b].bytes = zeros;
            st.vs.buffers[b].bytes_len = st.fs.buffers[b].bytes_len = sizeof(zeros);
        }
        const double vp[6] = {0, 0, W, H, 0, 1};
        memcpy(st.viewport, vp, sizeof(vp));
        st.depth_compare = 7;
        struct mfrp_draw dr = {.primitive = 4, .vertex_count = 4, .instance_count = 1};
        uint64_t us;
        if (pass && mfrp_draw(pass, &st, &dr, err, sizeof(err)) && mfrp_pass_end(pass, &us, err, sizeof(err)))
            drawn++;
        else
            printf("  draw %s + %s: %s\n", names[best], fn, err);
        mfrp_pipeline_destroy(pl);
        free(vs);
        free(fs);
    }
    printf("smoke: %d pairs, %d pipelines, %d drawn, %d need custom_fn (linked by the plug-in)\n", pairs, made, drawn,
           linked);
    check(pairs && drawn == made && made + linked == pairs, "every other RenderBox fragment function draws");
    mfcpu_mem_unregister(h_img);
    free(img);
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s AIRDIR\n", argv[0]);
        return 2;
    }
    size_t vs_size = 0, fs_size = 0;
    void *vs = slurp(argv[1], "plane__vertex", &vs_size), *fs = slurp(argv[1], "plane_color_fragment", &fs_size);
    if (!vs || !fs) {
        fprintf(stderr, "plane__vertex / plane_color_fragment not found in %s\n", argv[1]);
        return 2;
    }
    char err[256] = "";
    check(mfcs_init(0) == 1, "mfcs_init reports the CPU back end");
    struct mfrp_pipeline_desc d;
    memset(&d, 0, sizeof(d));
    d.vs_bitcode = vs;
    d.vs_size = vs_size;
    d.vs_name = "plane__vertex";
    d.fs_bitcode = fs;
    d.fs_size = fs_size;
    d.fs_name = "plane_color_fragment";
    d.rasterization_enabled = 1;
    d.sample_count = 1;
    d.color[0] = (struct mfrp_color_desc){.pixel_format = 80, .blend = 1, .src_rgb = 1, .dst_rgb = 5, .op_rgb = 0,
                                          .src_a = 1, .dst_a = 5, .op_a = 0, .write_mask = 15};
    struct mfrp_pipeline *pl = mfrp_pipeline_create(&d, err, sizeof(err));
    check(pl != NULL, "pipeline plane__vertex / plane_color_fragment");
    if (!pl) {
        printf("  %s\n", err);
        return 1;
    }
    uint8_t *img = calloc(W * H, 4), *ms = calloc(W * H * 4, 4), *res = calloc(W * H, 4);
    uint32_t va = 0, h_img = mfcpu_mem_register(img, W * H * 4, &va);
    uint32_t h_ms = mfcpu_mem_register(ms, W * H * 16, &va), h_res = mfcpu_mem_register(res, W * H * 4, &va);
    check(h_img && h_ms && h_res, "memory registered");

    static const uint8_t blue[4] = {255, 0, 0, 255}, red[4] = {0, 0, 255, 255}, mix[4] = {128, 0, 128, 255};
    int ok = draw_rect(pl, 1, h_img, W * 4, 0, (const float[4]){1, 0, 0, 1}, err);
    check(ok, "opaque draw");
    if (!ok) printf("  %s\n", err);
    check(count_bad(img, W * 4, red, blue, 0) == 0, "opaque red rectangle on blue, exact edges");
    /* the rectangle is x in [16, 48), y in [12, 36): the extent is that plus the 2-pixel margin */
    check(rect_extent_known && rect_extent[0] == 14 && rect_extent[1] == 10 && rect_extent[2] == 50 &&
              rect_extent[3] == 38,
          "draw extent covers the rectangle with its margin");
    check(!point_extent_known, "no extent for points");
    check(empty_extent_ok, "a draw without vertices has an empty extent");

    ok = draw_rect(pl, 1, h_img, W * 4, 0, (const float[4]){0.5f, 0, 0, 0.5f}, err);
    check(ok, "blended draw");
    check(count_bad(img, W * 4, mix, blue, 1) == 0, "premultiplied 50% red over blue, no seam on the diagonal");

    ok = draw_rect(pl, 4, h_ms, W * 8, h_res, (const float[4]){1, 0, 0, 1}, err);
    check(ok, "4x multisampled draw with resolve");
    if (!ok) printf("  %s\n", err);
    check(count_bad(res, W * 4, red, blue, 0) == 0, "resolved rectangle");

    textured(argv[1], err);
    if (argc > 2 && !strcmp(argv[2], "--all")) smoke_all(argv[1]);
    printf("%s\n", failures ? "FAILED" : "ALL PASS");
    return failures ? 1 : 0;
}
