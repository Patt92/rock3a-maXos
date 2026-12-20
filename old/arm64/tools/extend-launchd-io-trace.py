from pathlib import Path
r=Path('/mnt/build/ravynOS');x=r/'src/ravynos/Kernel/xnu';p=x/'bsd/vfs/vfs_syscalls.c';s=p.read_text();needle='\tif ((error = vn_open_auth(ndp, &flags, vap))) {';assert s.count(needle)==1;s=s.replace(needle,needle+'''
#if defined(ARM64_BOARD_CONFIG_BCM2837)
        if (proc_pid(p) == 1) printf("RAVYN LAUNCHD OPEN FAIL: error=%d\\n", error);
#endif
''');needle='\t*retval = indx;\n\n\treturn 0;\nbad:';assert s.count(needle)==1;s=s.replace(needle,'''\t*retval = indx;
#if defined(ARM64_BOARD_CONFIG_BCM2837)
    if (proc_pid(p) == 1) printf("RAVYN LAUNCHD OPEN OK: fd=%d\\n", indx);
#endif
\treturn 0;
bad:''');p.write_text(s)
p=x/'bsd/kern/sys_generic.c';s=p.read_text();b=r/'arm64/build/source-before/sys-generic-before-launchd-trace.c';assert not b.exists();b.write_text(s);needle='''\terror = dofileread(&context, fp, uap->cbuf, uap->nbyte,
\t    (off_t)-1, 0, retval);
''';assert s.count(needle)==1;s=s.replace(needle,needle+'''#if defined(ARM64_BOARD_CONFIG_BCM2837)
    if (proc_pid(p) == 1) printf("RAVYN LAUNCHD READ: fd=%d error=%d bytes=%lld\\n", fd, error, error ? -1LL : (long long)*retval);
#endif
''');p.write_text(s)