/* Host decoder for passes the Metal plug-in wrote after a GPU failure (mfmali_draw.c dump_failure): maps the
 * dumped pass descriptors and shader region at their GPU addresses and prints pandecode's decoding of the
 * vertex/tiler chain and the fragment job, with the shaders disassembled. Memory outside the dump (targets,
 * textures, buffers) is reported unmapped by pandecode.
 * usage: mali_decode DUMP.bin [VA:BYTES ...] REPORT.txt   (built by build-rock3a-mali-m3.py decode); each
 * VA:BYTES (hex) also disassembles that much shader code from the dumped shader region. */
#include "compiler/pan_compiler.h"
#include "genxml/decode.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct dump {
    char magic[8];
    uint64_t pass_va, shader_va, head_va, frag_va;
    uint32_t pass_bytes, shader_bytes;
};

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s DUMP.bin [VA:BYTES ...] REPORT.txt\n", argv[0]);
        return 2;
    }
    FILE *f = fopen(argv[1], "rb");
    struct dump h;
    if (!f || fread(&h, sizeof(h), 1, f) != 1 || memcmp(h.magic, "MFMALID1", 8)) {
        fprintf(stderr, "%s is not a dump\n", argv[1]);
        return 1;
    }
    uint8_t *pass = malloc(h.pass_bytes ? h.pass_bytes : 1), *shaders = malloc(h.shader_bytes ? h.shader_bytes : 1);
    if (!pass || !shaders || fread(pass, 1, h.pass_bytes, f) != h.pass_bytes ||
        fread(shaders, 1, h.shader_bytes, f) != h.shader_bytes) {
        fprintf(stderr, "short dump\n");
        return 1;
    }
    fclose(f);
    if (!freopen(argv[argc - 1], "w", stdout) || !freopen(argv[argc - 1], "a", stderr)) return 1;
    printf("pass 0x%llx (%u bytes), shaders 0x%llx (%u bytes), head 0x%llx, fragment 0x%llx\n",
           (unsigned long long)h.pass_va, h.pass_bytes, (unsigned long long)h.shader_va, h.shader_bytes,
           (unsigned long long)h.head_va, (unsigned long long)h.frag_va);
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, h.pass_va, pass, h.pass_bytes, "pass");
    pandecode_inject_mmap(dec, h.shader_va, shaders, h.shader_bytes, "shaders");
    const unsigned gpu_id = 0x74021000;
    if (h.head_va) pandecode_jc(dec, h.head_va, gpu_id);
    pandecode_jc(dec, h.frag_va, gpu_id);
    pandecode_destroy_context(dec);
    for (int i = 2; i < argc - 1; ++i) {
        unsigned long long va = 0, bytes = 0;
        if (sscanf(argv[i], "%llx:%llx", &va, &bytes) != 2 || va < h.shader_va ||
            va - h.shader_va + bytes > h.shader_bytes) {
            printf("bad range %s\n", argv[i]);
            continue;
        }
        printf("\n== disassembly 0x%llx (%llu bytes)\n", va, bytes);
        fflush(stdout);
        pan_disassemble(stdout, shaders + (va - h.shader_va), bytes, gpu_id, false);
    }
    return 0;
}
