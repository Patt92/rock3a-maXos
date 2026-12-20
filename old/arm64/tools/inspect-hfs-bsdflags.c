#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <hfs/hfsplus.h>
#include <common.h>
char endianness;
int main(int argc, char **argv) {
    uint16_t endian_probe = 1;
    if (argc < 3) {
        fprintf(stderr, "usage: %s image.hfs path [path ...]\n", argv[0]);
        return 2;
    }
    endianness = (*(uint8_t *)&endian_probe) ? IS_LITTLE_ENDIAN : IS_BIG_ENDIAN;
    io_func *io = openFlatFileRO(argv[1]);
    if (!io) { perror("openFlatFileRO"); return 2; }
    Volume *volume = openVolume(io);
    if (!volume) { fprintf(stderr, "openVolume failed\n"); return 2; }
    int missing = 0;
    for (int i = 2; i < argc; ++i) {
        HFSPlusCatalogRecord *record = getRecordFromPath(argv[i], volume, NULL, NULL);
        if (!record) {
            printf("%s: MISSING\n", argv[i]);
            missing = 1;
            continue;
        }
        if (record->recordType == kHFSPlusFileRecord) {
            HFSPlusCatalogFile *f = (HFSPlusCatalogFile *)record;
            printf("%s: type=file cnid=%u uid=%u gid=%u mode=%06o adminFlags=0x%02x ownerFlags=0x%02x bsdFlags=0x%08x\n",
                   argv[i], f->fileID, f->permissions.ownerID, f->permissions.groupID,
                   f->permissions.fileMode, f->permissions.adminFlags, f->permissions.ownerFlags,
                   ((uint32_t)f->permissions.adminFlags << 16) | f->permissions.ownerFlags);
        } else if (record->recordType == kHFSPlusFolderRecord) {
            HFSPlusCatalogFolder *f = (HFSPlusCatalogFolder *)record;
            printf("%s: type=directory cnid=%u uid=%u gid=%u mode=%06o adminFlags=0x%02x ownerFlags=0x%02x bsdFlags=0x%08x\n",
                   argv[i], f->folderID, f->permissions.ownerID, f->permissions.groupID,
                   f->permissions.fileMode, f->permissions.adminFlags, f->permissions.ownerFlags,
                   ((uint32_t)f->permissions.adminFlags << 16) | f->permissions.ownerFlags);
        } else {
            printf("%s: recordType=%d\n", argv[i], record->recordType);
        }
        free(record);
    }
    return missing;
}
