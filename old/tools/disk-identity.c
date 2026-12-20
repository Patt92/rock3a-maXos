/* Read-only disk identity/blank-target guard for this isolated VM experiment. */
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/mount.h>
#include <sys/ioctl.h>
#include <sys/disk.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

int main(int argc, char **argv)
{
    if (argc != 2 && argc != 3) return 2;
    const char *path = argv[1];
    if (strncmp(path, "/dev/rdisk", 10) || !path[10]) return 2;
    for (const char *p = path+10; *p; ++p) if (*p < '0' || *p > '9') return 2;
    int fd = open(path, O_RDONLY);
    if (fd < 0) { perror("open"); return 1; }
    struct stat st; uint32_t blockSize = 0; uint64_t blocks = 0;
    if (fstat(fd, &st) || !S_ISCHR(st.st_mode) ||
        ioctl(fd, DKIOCGETBLOCKSIZE, &blockSize) ||
        ioctl(fd, DKIOCGETBLOCKCOUNT, &blocks) || !blockSize ||
        blocks > UINT64_MAX/blockSize) { perror("disk identity"); close(fd); return 1; }
    uint64_t bytes = blocks * blockSize;
    unsigned char header[512];
    if (pread(fd, header, sizeof(header), 0) != sizeof(header)) { perror("header"); close(fd); return 1; }
    printf("device=%s block_size=%u block_count=%llu bytes=%llu header=", path, blockSize,
           (unsigned long long)blocks, (unsigned long long)bytes);
    for (unsigned i=0; i<8; ++i) printf("%02x",header[i]);
    puts("");
    if (argc == 3) {
        char *end; errno=0; uint64_t expected=strtoull(argv[2],&end,10);
        if (errno || !expected || *end || expected != bytes) { fputs("SIZE MISMATCH\n",stderr); close(fd); return 1; }
        char blockPath[64]; snprintf(blockPath,sizeof(blockPath),"/dev/disk%s",path+10);
        struct statfs *mounts; int count=getmntinfo(&mounts,MNT_NOWAIT);
        if (count <= 0) { fputs("Cannot inspect mounts\n",stderr); close(fd); return 1; }
        size_t length=strlen(blockPath);
        for (int i=0;i<count;++i) {
            const char *source=mounts[i].f_mntfromname;
            if (!strncmp(source,blockPath,length) && (!source[length] || source[length]=='s')) {
                fprintf(stderr,"REFUSE MOUNTED TARGET: %s\n",source); close(fd); return 1;
            }
        }
        static unsigned char data[65536];
        for (off_t offset=0;offset<1048576;offset+=sizeof(data)) {
            if (pread(fd,data,sizeof(data),offset)!=sizeof(data)) { perror("blank check"); close(fd); return 1; }
            for (unsigned i=0;i<sizeof(data);++i) if(data[i]) {
                fprintf(stderr,"REFUSE NONBLANK TARGET at %llu\n",(unsigned long long)(offset+i)); close(fd); return 1;
            }
        }
        puts("BLANK_UNMOUNTED_EXPECTED_SIZE_OK prefix_bytes=1048576");
    }
    close(fd); return 0;
}
