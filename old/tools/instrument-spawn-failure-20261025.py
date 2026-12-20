from pathlib import Path
import difflib,hashlib,json
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');root=r/'src/ravynos';relative=Path('Kernel/xnu/bsd/kern/kern_exec.c');p=root/relative;s=p.read_text();before=s
backup=r/'build/spawntrace-before-20261025'/relative;assert not backup.exists();backup.parent.mkdir(parents=True,exist_ok=True);backup.write_text(s)
helper='''/* Bounded, opt-in diagnostics: observe spawn failure without touching PID1. */
static boolean_t
ravyn_spawntrace_enabled(void)
{
    int enabled = 0;
    return PE_parse_boot_argn("ravyn_spawntrace", &enabled, sizeof(enabled)) && enabled;
}

static void
ravyn_spawntrace(proc_t parent, user_addr_t user_path, int error, int line,
    const struct image_params *imgp, user_size_t attr_size)
{
    static volatile uint32_t count;
    if (!error || !ravyn_spawntrace_enabled() || OSIncrementAtomic(&count) >= 96) {
        return;
    }
    char path[160] = {0};
    size_t copied = 0;
    if (copyinstr(user_path, path, sizeof(path), &copied)) {
        strlcpy(path, "<unreadable-or-long>", sizeof(path));
    }
    kprintf("RAVYN-SPAWN-FAIL parent=%d name=%s error=%d line=%d path=%s attr_size=%llu\\n",
        parent->p_pid, parent->p_comm, error, line, path, (unsigned long long)attr_size);
    if (imgp && imgp->ip_px_sa) {
        const struct _posix_spawnattr *sa = imgp->ip_px_sa;
        kprintf("RAVYN-SPAWN-ATTR flags=0x%x apptype=0x%x qos=%llu role=0x%llx thread_limit=%d max_addr=0x%llx\\n",
            (unsigned short)sa->psa_flags, sa->psa_apptype, (unsigned long long)sa->psa_qos_clamp,
            (unsigned long long)sa->psa_darwin_role, sa->psa_thread_limit,
            (unsigned long long)sa->psa_max_addr);
    }
}

'''
# Place before the real port-action implementation, after its preceding comment.
start=s.index('static errno_t\nexec_handle_port_actions(struct image_params *imgp,\n    struct exec_port_actions *actions)\n{')
s=s[:start]+helper+s[start:]
start=s.index('static errno_t\nexec_handle_port_actions(struct image_params *imgp,\n    struct exec_port_actions *actions)\n{');end=s.index('\n/*\n * exec_handle_file_actions',start)
part=s[start:end];part=part.replace('kern_return_t kr;','kern_return_t kr = KERN_SUCCESS;\n\tint ravyn_port_failure_line = 0;')
part=part.replace('ret = EINVAL;', 'ravyn_port_failure_line = __LINE__; ret = EINVAL;')
needle='done:\n\tif (0 != ret) {'
assert part.count(needle)==1
part=part.replace(needle,'''done:
    if (ret && act && ravyn_spawntrace_enabled()) {
        static volatile uint32_t port_count;
        if (OSIncrementAtomic(&port_count) < 96) {
            kprintf("RAVYN-SPAWN-PORT error=%d line=%d kr=%u type=%d which=%d mask=0x%x behavior=0x%x flavor=%d port=0x%x\\n",
                ret, ravyn_port_failure_line, kr, act->port_type, act->which,
                act->mask, act->behavior, act->flavor, act->new_port);
        }
    }
\tif (0 != ret) {''')
s=s[:start]+part+s[end:]
start=s.index('int\nposix_spawn(proc_t ap,');end=s.index('\n/*\n * proc_exec_switch_task',start)
part=s[start:end]
part=part.replace('struct user__posix_spawn_args_desc px_args;','struct user__posix_spawn_args_desc px_args = {0};\n\tint ravyn_spawn_failure_line = 0;')
part=part.replace('goto bad;', '{ ravyn_spawn_failure_line = __LINE__; goto bad; }')
needle='bad:\n\n\tif (error == 0) {';assert part.count(needle)==1
part=part.replace(needle,'bad:\n\travyn_spawntrace(ap, uap->path, error, ravyn_spawn_failure_line, imgp, px_args.attr_size);\n\n\tif (error == 0) {')
needle='\t\t    psa->psa_darwin_role, &port_actions);';assert part.count(needle)==1
part=part.replace(needle,needle+'\n\t\travyn_spawntrace(ap, uap->path, error, __LINE__, imgp, px_args.attr_size);')
s=s[:start]+part+s[end:]
p.write_text(s)
patch=''.join(difflib.unified_diff(before.splitlines(True),s.splitlines(True),fromfile='a/'+str(relative),tofile='b/'+str(relative)))
for base in (r,w):(base/'patches/monterey-spawn-failure-trace-20261025.patch').write_text(patch)
report={'source':str(p),'before_sha256':hashlib.sha256(before.encode()).hexdigest(),'after_sha256':hashlib.sha256(s.encode()).hexdigest(),'patch_sha256':hashlib.sha256(patch.encode()).hexdigest(),'behavior':'Only opt-in ravyn_spawntrace=1 bounded error-site/attribute/port-action logging. No spawn validation or credential policy changed. No PID1 debugger in next boot.','runtime':'UNTESTED'}
for base in (r,w):(base/'logs/monterey-spawn-failure-trace-source-20261025.json').write_text(json.dumps(report,indent=2)+'\n')
print(report)
