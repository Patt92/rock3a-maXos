from pathlib import Path
import re,shutil,json
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
files=["security/mac_policy_v80.h","security/mac_internal.h","security/mac_mach.c","security/mac_mach_internal.h","osfmk/kern/ast.h","osfmk/kern/debug.h","osfmk/kern/thread.h","osfmk/kern/thread_act.c","osfmk/kern/telemetry.h","osfmk/kern/telemetry.c","config/MACFramework.exports"]
b=r/"build/monterey-mac-v80-telemetry-before";b.mkdir()
for f in files:
 p=b/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,z):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a,s.count(a));p.write_text(s.replace(a,z))
# Packed on-wire records must be identical, not inferred from kernel version.
records=[]
for name in ["micro_snapshot","task_snapshot","thread_snapshot"]:
 pattern=r"struct "+name+r"\s*\{.*?\}\s*__attribute__\s*\(\(\s*packed\s*\)\)\s*;"
 a=re.search(pattern,(x/"osfmk/kern/debug.h").read_text(),re.S);z=re.search(pattern,(ref/"osfmk/kern/debug.h").read_text(),re.S);assert a and z,name
 canon=lambda q:" ".join(re.sub(r"/\*.*?\*/","",q,flags=re.S).split())
 assert canon(a[0])==canon(z[0]),name
 records.append(name)
s=(ref/"security/mac_policy.h").read_text();m=re.search(r"typedef void mpo_thread_telemetry_t\([^;]*;",s,re.S);assert m
edit("security/mac_policy_v80.h","struct mac_policy_ops_v80 {",m[0]+"\n\nstruct mac_policy_ops_v80 {")
edit("security/mac_policy_v80.h","uintptr_t unsupported_slot_200;","mpo_thread_telemetry_t *mpo_thread_telemetry;")
edit("security/mac_policy_v80.h","__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_200)","__builtin_offsetof(struct mac_policy_ops_v80, mpo_thread_telemetry)")
edit("security/mac_policy_v80.h","\tif (modern->unsupported_slot_200 != 0) return ENOTSUP;\n","")
macro=r'''
#define MAC_PERFORM_V80_ONE(operation, args) do { \
    if (mpc->mpc_runtime_flags & MPC_RUNTIME_FLAG_RAVYN_OPS_V80) { \
        const struct mac_policy_ops_v80 *v80 = \
            (const struct mac_policy_ops_v80 *)(const void *)mpc->mpc_ops; \
        if (v80->mpo_ ## operation != NULL) v80->mpo_ ## operation args; \
    } \
} while (0)

#define MAC_PERFORM_V80(operation, args) do { \
    struct mac_policy_conf *mpc; \
    u_int i; \
    for (i = 0; i < mac_policy_list.staticmax; i++) { \
        mpc = mac_policy_list.entries[i].mpc; \
        if (mpc != NULL) MAC_PERFORM_V80_ONE(operation, args); \
    } \
    if (mac_policy_list_conditional_busy() != 0) { \
        for (; i <= mac_policy_list.maxindex; i++) { \
            mpc = mac_policy_list.entries[i].mpc; \
            if (mpc != NULL) MAC_PERFORM_V80_ONE(operation, args); \
        } \
        mac_policy_list_unbusy(); \
    } \
} while (0)

'''
edit("security/mac_internal.h","#define MAC_CHECK(check, args...)",macro+"#define MAC_CHECK(check, args...)")
edit("security/mac_mach.c","#include <kern/task.h>","#include <kern/task.h>\n#include <kern/telemetry.h>")
p=x/"security/mac_mach.c";p.write_text(p.read_text()+"""
/* Explicit modern MAC telemetry, preserving the legacy user-return hooks. */
int
mac_schedule_telemetry(void)
{
#if CONFIG_TELEMETRY
    return telemetry_macf_mark_curthread();
#else
    return ENOTSUP;
#endif
}

void
mac_thread_telemetry(struct thread *thread, int error, const void *data, size_t length)
{
    MAC_PERFORM_V80(thread_telemetry, (thread, error, data, length));
}
""")
edit("security/mac_mach_internal.h","int\tmac_schedule_userret(void);","int\tmac_schedule_userret(void);\nint mac_schedule_telemetry(void);\nvoid mac_thread_telemetry(struct thread *, int, const void *, size_t);")
edit("config/MACFramework.exports","_mac_policy_register_v80","_mac_policy_register_v80\n_mac_schedule_telemetry")
edit("osfmk/kern/ast.h","#define AST_NONE","#define AST_TELEMETRY_MACF      0x1000000 /* pinned modern MACF sample request */\n\n#define AST_NONE")
edit("osfmk/kern/ast.h","AST_TELEMETRY_PMI | AST_TELEMETRY_IO)","AST_TELEMETRY_PMI | AST_TELEMETRY_IO | AST_TELEMETRY_MACF)")
edit("osfmk/kern/debug.h","\tkPMIRecord              = 0x10,","\tkPMIRecord              = 0x10,\n\tkMACFRecord             = 0x20,")
edit("osfmk/kern/thread.h","extern void act_set_io_telemetry_ast(thread_t);","extern void act_set_io_telemetry_ast(thread_t);\nextern void act_set_macf_telemetry_ast(thread_t);")
p=x/"osfmk/kern/thread_act.c";p.write_text(p.read_text()+"\nvoid\nact_set_macf_telemetry_ast(thread_t thread)\n{\n\tact_set_ast(thread, AST_TELEMETRY_MACF);\n}\n")
edit("osfmk/kern/telemetry.h","extern void telemetry_init(void);","extern void telemetry_init(void);\nextern int telemetry_macf_mark_curthread(void);")
edit("osfmk/kern/telemetry.c","#include <sys/kdebug.h>","#include <sys/kdebug.h>\n#include <sys/errno.h>\n#include <security/mac_mach_internal.h>")
edit("osfmk/kern/telemetry.c","void telemetry_take_sample(thread_t thread, uint8_t microsnapshot_flags, struct micro_snapshot_buffer * current_buffer);","void telemetry_take_sample(thread_t thread, uint8_t microsnapshot_flags, struct micro_snapshot_buffer * current_buffer);\nstatic void telemetry_take_sample_internal(thread_t, uint8_t, struct micro_snapshot_buffer *, bool);")
edit("osfmk/kern/telemetry.c","lck_mtx_t telemetry_pmi_mtx;","lck_mtx_t telemetry_pmi_mtx;\nstatic lck_mtx_t telemetry_macf_mtx;\nstatic struct micro_snapshot_buffer telemetry_macf_buffer;")
edit("osfmk/kern/telemetry.c","\tlck_mtx_init(&telemetry_pmi_mtx, &telemetry_lck_grp, LCK_ATTR_NULL);","\tlck_mtx_init(&telemetry_pmi_mtx, &telemetry_lck_grp, LCK_ATTR_NULL);\n\tlck_mtx_init(&telemetry_macf_mtx, &telemetry_lck_grp, LCK_ATTR_NULL);")
# Error delivery never fabricates a valid record.
helper="""
static void
telemetry_macf_error(thread_t thread, bool macf, int error)
{
#if CONFIG_MACF
    if (macf) mac_thread_telemetry(thread, error, NULL, 0);
#else
    (void)thread; (void)macf; (void)error;
#endif
}

int
telemetry_macf_mark_curthread(void)
{
#if CONFIG_MACF
    thread_t thread = current_thread();
    if (thread->task == kernel_task) return EINVAL;
    lck_mtx_lock(&telemetry_macf_mtx);
    if (telemetry_macf_buffer.buffer == 0) {
        vm_offset_t address = 0;
        kern_return_t kr = kmem_alloc(kernel_map, &address,
            TELEMETRY_DEFAULT_BUFFER_SIZE, VM_KERN_MEMORY_SECURITY);
        if (kr != KERN_SUCCESS) {
            lck_mtx_unlock(&telemetry_macf_mtx);
            return ENOMEM;
        }
        bzero((void *)address, TELEMETRY_DEFAULT_BUFFER_SIZE);
        telemetry_macf_buffer.buffer = address;
        telemetry_macf_buffer.size = TELEMETRY_DEFAULT_BUFFER_SIZE;
    }
    lck_mtx_unlock(&telemetry_macf_mtx);
    act_set_macf_telemetry_ast(thread);
    return 0;
#else
    return ENOTSUP;
#endif
}

"""
edit("osfmk/kern/telemetry.c","void\ntelemetry_init(void)",helper+"void\ntelemetry_init(void)")
edit("osfmk/kern/telemetry.c","\ttelemetry_take_sample(thread, microsnapshot_flags, &telemetry_buffer);","""#if CONFIG_MACF
    if (reasons & AST_TELEMETRY_MACF) {
        telemetry_take_sample_internal(thread, microsnapshot_flags | kMACFRecord,
            &telemetry_macf_buffer, true);
    }
#endif
    if (reasons & (AST_TELEMETRY_IO | AST_TELEMETRY_USER |
        AST_TELEMETRY_KERNEL | AST_TELEMETRY_PMI)) {
        telemetry_take_sample(thread, microsnapshot_flags, &telemetry_buffer);
    }""")
# Keep the original exported/public function signature and normal sampler path.
needle="void\ntelemetry_take_sample(thread_t thread, uint8_t microsnapshot_flags, struct micro_snapshot_buffer * current_buffer)\n{"
edit("osfmk/kern/telemetry.c",needle,"""void
telemetry_take_sample(thread_t thread, uint8_t microsnapshot_flags, struct micro_snapshot_buffer *current_buffer)
{
    telemetry_take_sample_internal(thread, microsnapshot_flags, current_buffer, false);
}

static void
telemetry_take_sample_internal(thread_t thread, uint8_t microsnapshot_flags,
    struct micro_snapshot_buffer *current_buffer, bool macf)
{""")
p=x/"osfmk/kern/telemetry.c";s=p.read_text();a=s.index("static void\ntelemetry_take_sample_internal(");end=s.index("\n#if TELEMETRY_DEBUG",a);part=s[a:end]
part=part.replace("\tboolean_t notify = FALSE;","\tboolean_t notify = FALSE;\n\tbool record_complete = false;")
# Two early readiness exits occur before stack allocation.
part=part.replace("if (thread == THREAD_NULL) {\n\t\treturn;","if (thread == THREAD_NULL) {\n\t\treturn;")
old="if ((task == TASK_NULL) || (task == kernel_task) || task_did_exec(task) || task_is_exec_copy(task)) {\n\t\treturn;"
assert old in part;part=part.replace(old,old.replace("\t\treturn;","\t\ttelemetry_macf_error(thread, macf, EBUSY);\n\t\treturn;"))
old="""\tuintptr_t frames[128];
\tbool user64_regs = false;
\tint bterror = 0;
\tbtcount = backtrace_user(frames,
\t    sizeof(frames) / sizeof(frames[0]), &bterror, &user64_regs, NULL);
\tif (bterror != 0) {
\t\treturn;
\t}"""
new="""\tuintptr_t frames_stack[128];
\tuintptr_t *frames = frames_stack;
\tsize_t frame_capacity = 128;
\tbool frames_allocated = false, truncated = false;
\tbool user64_regs = false;
\tint bterror = 0;
\tbtcount = backtrace_user(frames, frame_capacity, &bterror,
\t    &user64_regs, macf ? &truncated : NULL);
\t/* The old walker has no continuation address. Rewalk the stable current
\t * user stack with a larger bounded buffer, rather than dropping tail frames. */
\twhile (macf && truncated && bterror == 0 && frame_capacity < 1280) {
\t\tif (frames_allocated) kfree(frames, frame_capacity * sizeof(*frames));
\t\tframe_capacity += 128;
\t\tframes = kalloc(frame_capacity * sizeof(*frames));
\t\tframes_allocated = frames != NULL;
\t\tif (frames == NULL) { bterror = ENOMEM; break; }
\t\ttruncated = false;
\t\tbtcount = backtrace_user(frames, frame_capacity, &bterror,
\t\t    &user64_regs, &truncated);
\t}
\tif (macf && truncated && bterror == 0) bterror = EOVERFLOW;
\tif (bterror != 0) {
\t\tif (frames_allocated) kfree(frames, frame_capacity * sizeof(*frames));
\t\ttelemetry_macf_error(thread, macf, bterror);
\t\treturn;
\t}"""
assert old in part;part=part.replace(old,new)
old="\t\tif ((uuid_info_array = (char *)kalloc(uuid_info_array_size)) == NULL) {\n\t\t\treturn;"
assert old in part;part=part.replace(old,"\t\tif ((uuid_info_array = (char *)kalloc(uuid_info_array_size)) == NULL) {\n\t\t\tif (frames_allocated) kfree(frames, frame_capacity * sizeof(*frames));\n\t\t\ttelemetry_macf_error(thread, macf, ENOMEM);\n\t\t\treturn;")
assert part.count("\tTELEMETRY_LOCK();")==1;part=part.replace("\tTELEMETRY_LOCK();","\tif (macf) lck_mtx_lock(&telemetry_macf_mtx); else TELEMETRY_LOCK();")
old="cancel_sample:\n\tTELEMETRY_UNLOCK();";assert old in part
new="""\trecord_complete = true;
cancel_sample:
#if CONFIG_MACF
\tif (macf) {
\t\tif (record_complete) {
\t\t\tmac_thread_telemetry(thread, 0,
\t\t\t    (const void *)(current_buffer->buffer + current_record_start),
\t\t\t    current_buffer->current_position - current_record_start);
\t\t} else {
\t\t\tmac_thread_telemetry(thread, ENOSPC, NULL, 0);
\t\t}
\t}
#endif
\tif (macf) lck_mtx_unlock(&telemetry_macf_mtx); else TELEMETRY_UNLOCK();"""
part=part.replace(old,new)
# Free only the optional heap stack; original UUID allocation lifetime retained.
old="\tif (uuid_info_array != NULL) {\n\t\tkfree(uuid_info_array, uuid_info_array_size);\n\t}"
assert part.count(old)==1;part=part.replace(old,old+"\n\tif (frames_allocated) kfree(frames, frame_capacity * sizeof(*frames));")
s=s[:a]+part+s[end:];p.write_text(s)
(r/"logs/monterey-mac-v80-telemetry-source.json").write_text(json.dumps({"files":files,"record_definitions_equal":records,"reference":"xnu-8020.140.41","ast_bit":"0x1000000","stack_cap":1280,"native_tested":False},indent=2)+"\n")
print("Implemented real MACF AST scheduling, owned sample buffer/lock and typed record/error delivery.")
