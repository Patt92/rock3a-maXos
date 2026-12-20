from pathlib import Path
r=Path('/mnt/build/ravynOS');p=r/'src/ravynos/Kernel/xnu/bsd/vfs/vfs_syscalls.c';s=p.read_text();b=r/'arm64/build/source-before/vfs-before-launchd-trace.c';assert not b.exists();b.write_text(s)
needle='\tproc_t p = vfs_context_proc(ctx);\n\tuthread_t uu = get_bsdthread_info(vfs_context_thread(ctx));';assert s.count(needle)==1
s=s.replace(needle,'''\tproc_t p = vfs_context_proc(ctx);
#if defined(ARM64_BOARD_CONFIG_BCM2837)
    if (proc_pid(p) == 1 && UIO_SEG_IS_USER_SPACE(ndp->ni_segflg)) {
        char path[256];
        size_t done;
        if (copyinstr(ndp->ni_dirp, path, sizeof(path), &done) == 0)
            printf("RAVYN LAUNCHD OPEN: flags=0x%x path=%s\\n", uflags, path);
    }
#endif
\tuthread_t uu = get_bsdthread_info(vfs_context_thread(ctx));''')
needle='''\terror = getdirentries_common(uap->fd, uap->buf, bufsize,
\t    &bytesread, &offset, &eofflag, VNODE_READDIR_EXTENDED);
''';assert s.count(needle)==1
s=s.replace(needle,needle+'''#if defined(ARM64_BOARD_CONFIG_BCM2837)
    if (proc_pid(p) == 1)
        printf("RAVYN LAUNCHD READDIR: fd=%d error=%d bytes=%lld\\n",
            uap->fd, error, error ? -1LL : (long long)bytesread);
#endif
''');p.write_text(s)