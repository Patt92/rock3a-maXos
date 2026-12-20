from pathlib import Path
import shutil,difflib,hashlib
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');root=r/'src/ravynos/Kernel/xnu'
files=['osfmk/ipc/mach_port.c','osfmk/ipc/ipc_port.c','osfmk/ipc/ipc_port.h','osfmk/kern/work_interval.c','osfmk/kern/work_interval.h','osfmk/mach/port.h']
before=r/'build/monterey-render-server-ports-before-20261024'
if not before.exists():
    for name in files:
        dst=before/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dst)
pending={name:(before/name).read_text() for name in files}
allowed={name:{text} for name,text in pending.items()}
def edit(name,old,new):
    s=pending[name];assert s.count(old)==1,(name,old[:70],s.count(old));pending[name]=s.replace(old,new);allowed[name].add(pending[name])
edit(files[0],'#include <kern/task.h>', '#include <kern/task.h>\n#include <kern/policy_internal.h>\n#include <kern/work_interval.h>')
edit(files[0],'''\tif (options->flags & MPO_TG_BLOCK_TRACKING) {
\t\treturn KERN_NOT_SUPPORTED;
\t}''','''\tif (options->flags & MPO_TG_BLOCK_TRACKING) {
#if CONFIG_THREAD_GROUPS || !defined(__x86_64__)
\t\t/* The performance-controller callouts are not backported for ARM. */
\t\treturn KERN_NOT_SUPPORTED;
#else
\t\t/* Monterey also compiles thread-group performance callouts out on
\t\t * Intel. Preserve its real authorization and typed work-interval
\t\t * validation before creating the guarded message queue. */
\t\tif (proc_get_effective_task_policy(current_task(), TASK_POLICY_ROLE) !=
\t\t    TASK_GRAPHICS_SERVER) {
\t\t\treturn KERN_DENIED;
\t\t}
\t\tif (!work_interval_port_type_render_server(options->work_interval_port)) {
\t\t\treturn KERN_INVALID_ARGUMENT;
\t\t}
\t\tinit_flags |= IPC_PORT_INIT_TG_BLOCK_TRACKING;
#endif
\t}''')
edit(files[2],'\tvoid            *ip_splabel;','\tvoid            *ip_splabel;\n\tboolean_t       ip_tg_block_tracking; /* Intel render-server port classification */')
edit(files[2],'\tIPC_PORT_INIT_FILTER_MESSAGE  = 0x00000008,','\tIPC_PORT_INIT_FILTER_MESSAGE  = 0x00000008,\n\tIPC_PORT_INIT_TG_BLOCK_TRACKING = 0x00000010,')
edit(files[1],'    port->ip_splabel = NULL;\n    if (flags', '    port->ip_splabel = NULL;\n\tport->ip_tg_block_tracking = (flags & IPC_PORT_INIT_TG_BLOCK_TRACKING) != 0;\n    if (flags')
# Reuse native send-right lookup, IKOT_WORK_INTERVAL validation and lifetime
# references. A port with the wrong kobject or interval type is rejected.
edit(files[3],'/*\n * work_interval_port_notify','''/* Validate the actual work-interval kobject and render-server type. */
boolean_t
work_interval_port_type_render_server(mach_port_name_t name)
{
\tstruct work_interval *interval = NULL;
\tif (port_name_to_work_interval(name, &interval) != KERN_SUCCESS) {
\t\treturn FALSE;
\t}
\tboolean_t render_server = (interval->wi_create_flags & WORK_INTERVAL_TYPE_MASK) ==
\t    WORK_INTERVAL_TYPE_CA_RENDER_SERVER;
\twi_release(interval);
\treturn render_server;
}

/*
 * work_interval_port_notify''')
edit(files[4],'extern kern_return_t\nkern_work_interval_destroy', 'extern boolean_t\nwork_interval_port_type_render_server(mach_port_name_t name);\n\nextern kern_return_t\nkern_work_interval_destroy')
edit(files[5],'/* Thread-group blocking tracking (not implemented here) */','/* Render-server blocking classification; performance callouts absent on Intel */')
patch=''
for name in files:assert (root/name).read_text() in allowed[name], 'unexpected concurrent change: '+name
for name in files:(root/name).write_text(pending[name])
for name in files:patch+=''.join(difflib.unified_diff((before/name).read_text().splitlines(True),(root/name).read_text().splitlines(True),fromfile='a/Kernel/xnu/'+name,tofile='b/Kernel/xnu/'+name))
for base in (r,w):(base/'patches/monterey-render-server-ports-20261024.patch').write_text(patch)
print('patch_sha256='+hashlib.sha256(patch.encode()).hexdigest())
