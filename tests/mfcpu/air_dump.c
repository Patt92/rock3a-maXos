/* Print the NIR air2nir makes of one AIR function (host debugging aid for mfcpu).
 * usage: air_dump FILE.bc NAME [ones]   ("ones": every function constant = 1) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air2nir.h"
#include "compiler/nir/nir.h"

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: %s FILE.bc NAME [ones]\n", argv[0]); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    fseek(f, 0, SEEK_END);
    size_t size = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    void *bc = malloc(size);
    if (fread(bc, 1, size, f) != size) return 1;
    fclose(f);
    glsl_type_singleton_init_or_ref();
    static struct mf_air_constants ones;
    for (unsigned k = 0; k < MF_AIR_MAX_FUNCTION_CONSTANTS; k++) { const uint8_t one = 1; mf_air_constant_set(&ones, k, &one, 1); }
    struct mf_air_varyings v = {0};
    struct mf_air_info info;
    char err[512];
    nir_shader *s = mf_air_to_nir(NULL, bc, size, argv[2], argc > 3 ? &ones : NULL, &v, &info, err, sizeof(err));
    if (!s) { fprintf(stderr, "FAIL %s\n", err); return 1; }
    nir_print_shader(s, stdout);
    printf("varyings:");
    for (unsigned i = 0; i < v.count; i++) printf(" [%u]%s", i, v.names[i]);
    printf("\nbuffers 0x%x textures 0x%x samplers 0x%x rts 0x%x inline samplers %u\n", info.buffer_mask,
           info.texture_mask, info.sampler_mask, info.render_target_mask, info.inline_sampler_count);
    return 0;
}
