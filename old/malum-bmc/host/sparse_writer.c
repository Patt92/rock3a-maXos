#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
#include <unistd.h>

static int read_exact(int fd, void *buf, size_t n) {
    uint8_t *p = (uint8_t *)buf;
    while (n > 0) {
        ssize_t r = read(fd, p, n);
        if (r < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        if (r == 0) return -1;
        p += r;
        n -= (size_t)r;
    }
    return 0;
}

static int pwrite_exact(int fd, const void *buf, size_t n, uint64_t off) {
    const uint8_t *p = (const uint8_t *)buf;
    while (n > 0) {
        ssize_t w = pwrite(fd, p, n, (off_t)off);
        if (w < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        p += w;
        off += (uint64_t)w;
        n -= (size_t)w;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: sparse_writer /dev/mmcblk0 [--discard]\n");
        return 2;
    }
    int fd = open(argv[1], O_RDWR);
    if (fd < 0) {
        perror("open");
        return 1;
    }
    if (argc >= 3 && strcmp(argv[2], "--discard") == 0) {
        /* The host skips all-zero chunks, so every byte it skips must already read as zero.
         * BLKDISCARD alone does not promise that (SD cards may erase to 0xFF or keep old
         * data), so it is only a wear hint; BLKZEROOUT is the guarantee. If zeroing fails
         * we stop before reading any data: a partly stale filesystem image is worse than none. */
        uint64_t dev_size = 0;
        if (ioctl(fd, BLKGETSIZE64, &dev_size) != 0 || dev_size == 0) {
            fprintf(stderr, "BLKGETSIZE64 failed (errno=%d)\n", errno);
            return 1;
        }
        uint64_t range[2] = { 0, dev_size };
        if (ioctl(fd, BLKDISCARD, range) == 0) {
            fprintf(stderr, "BLKDISCARD OK (%llu bytes)\n", (unsigned long long)dev_size);
        } else {
            fprintf(stderr, "BLKDISCARD skipped (errno=%d)\n", errno);
        }
        range[0] = 0;
        range[1] = dev_size;
        if (ioctl(fd, BLKZEROOUT, range) != 0) {
            fprintf(stderr, "BLKZEROOUT failed (errno=%d): refusing sparse write\n", errno);
            return 1;
        }
        fprintf(stderr, "BLKZEROOUT OK (%llu bytes)\n", (unsigned long long)dev_size);
    }
    fprintf(stderr, "READY\n");

    const size_t BUFSZ = 2 * 1024 * 1024;
    uint8_t *buf = (uint8_t *)malloc(BUFSZ);
    uint8_t *zeros = (uint8_t *)calloc(1, BUFSZ);
    if (!buf || !zeros) return 1;

    uint64_t written = 0, zeroed = 0;
    for (;;) {
        uint8_t hdr[12];
        if (read_exact(STDIN_FILENO, hdr, sizeof(hdr)) != 0) {
            fprintf(stderr, "unexpected EOF reading header\n");
            return 1;
        }
        uint64_t off = 0;
        uint32_t flen = 0;
        memcpy(&off, hdr, 8);
        memcpy(&flen, hdr + 8, 4);
        if (flen == 0) break; /* clean EOF sentinel */

        uint32_t is_zero = (flen & 0x80000000u) != 0;
        uint32_t len = flen & 0x7FFFFFFFu;
        if (len > BUFSZ) {
            fprintf(stderr, "chunk too large: %u\n", len);
            return 1;
        }
        if (is_zero) {
            if (pwrite_exact(fd, zeros, len, off) != 0) {
                perror("pwrite zero");
                return 1;
            }
            zeroed += len;
        } else {
            if (read_exact(STDIN_FILENO, buf, len) != 0) {
                fprintf(stderr, "unexpected EOF reading payload\n");
                return 1;
            }
            if (pwrite_exact(fd, buf, len, off) != 0) {
                perror("pwrite data");
                return 1;
            }
            written += len;
        }
    }
    if (fsync(fd) != 0) {
        perror("fsync");
        return 1;
    }
    close(fd);
    printf("SPARSE_WRITE_OK written=%llu zeroed=%llu\n",
           (unsigned long long)written, (unsigned long long)zeroed);
    fflush(stdout);
    return 0;
}
