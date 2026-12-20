#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <hfs/hfsplus.h>
#include <common.h>

char endianness;

static uint32_t
record_flags(HFSPlusCatalogRecord *record)
{
	if (record->recordType == kHFSPlusFileRecord) {
		HFSPlusCatalogFile *file = (HFSPlusCatalogFile *)record;
		return ((uint32_t)file->permissions.adminFlags << 16) |
		    file->permissions.ownerFlags;
	}
	if (record->recordType == kHFSPlusFolderRecord) {
		HFSPlusCatalogFolder *folder = (HFSPlusCatalogFolder *)record;
		return ((uint32_t)folder->permissions.adminFlags << 16) |
		    folder->permissions.ownerFlags;
	}
	return UINT32_MAX;
}

static void
set_restricted(HFSPlusCatalogRecord *record)
{
	if (record->recordType == kHFSPlusFileRecord) {
		((HFSPlusCatalogFile *)record)->permissions.adminFlags |= 0x08;
	} else if (record->recordType == kHFSPlusFolderRecord) {
		((HFSPlusCatalogFolder *)record)->permissions.adminFlags |= 0x08;
	}
}

int
main(int argc, char **argv)
{
	uint16_t endian_probe = 1;
	io_func *io;
	Volume *volume;
	int failed = 0;
	int i;

	if (argc < 3) {
		fprintf(stderr, "usage: %s image.hfs path [path ...]\n", argv[0]);
		return 2;
	}
	endianness = (*(uint8_t *)&endian_probe) ? IS_LITTLE_ENDIAN : IS_BIG_ENDIAN;
	io = openFlatFile(argv[1]);
	if (io == NULL) {
		perror("openFlatFile");
		return 2;
	}
	volume = openVolume(io);
	if (volume == NULL) {
		fprintf(stderr, "openVolume failed\n");
		io->close(io);
		return 2;
	}

	for (i = 2; i < argc; ++i) {
		HFSPlusCatalogRecord *record = getRecordFromPath(argv[i], volume, NULL, NULL);
		uint32_t before;
		if (record == NULL) {
			fprintf(stderr, "%s: MISSING\n", argv[i]);
			failed = 1;
			continue;
		}
		before = record_flags(record);
		if (before == UINT32_MAX) {
			fprintf(stderr, "%s: unsupported catalog record type %u\n",
			    argv[i], record->recordType);
			free(record);
			failed = 1;
			continue;
		}
		set_restricted(record);
		if (!updateCatalog(volume, record)) {
			fprintf(stderr, "%s: catalog update failed\n", argv[i]);
			failed = 1;
		} else {
			printf("%s: BSD flags 0x%08x -> 0x%08x\n",
			    argv[i], before, record_flags(record));
		}
		free(record);
	}
	closeVolume(volume);
	io->close(io);
	return failed ? 1 : 0;
}
