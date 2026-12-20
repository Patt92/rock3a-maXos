#!/usr/bin/env python3
"""Read-only audit of the existing Big Sur dyld notification backport."""
from pathlib import Path
import hashlib, json, re, subprocess, tempfile
r=Path(__file__).resolve().parents[2]; a=r/"arm64"
x=r/"src/ravynos/Kernel/xnu"
ref=a/"downloads/xnu-7195.141.2-dyld-notify"
out=a/"build/dyld-notify-source-audit-01"
out.mkdir(exist_ok=False)
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
paths=["osfmk/kern/task.c","osfmk/kern/task.h","osfmk/kern/ipc_tt.c",
       "osfmk/ipc/mach_kernelrpc.c","osfmk/kern/syscall_sw.c",
       "osfmk/mach/mach_traps.h","osfmk/mach/task.defs","osfmk/kdp/kdp_dyld.h",
       "security/mac_mach.c","security/mac_mach_internal.h"]
snapshot={rel:sha(x/rel) for rel in paths}
task=(x/"osfmk/kern/task.c").read_text()
defs=(x/"osfmk/mach/task.defs").read_text()
trap=(x/"osfmk/ipc/mach_kernelrpc.c").read_text()
ipc=(x/"osfmk/kern/ipc_tt.c").read_text()
server=a/"build/xnu/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/mach/task_server.c"
vmserver=a/"build/xnu/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/mach/mach_vm_server.c"
server_text=server.read_text()
wire={int(n):name for n,name in re.findall(r'__DeclareRcvRpc\((\d+), "([^"]+)"\)',
                                         server_text+vmserver.read_text())}
expected_wire={3455:"mach_task_is_self",3456:"task_dyld_process_info_notify_register",
               3457:"task_create_identity_token",3458:"task_identity_token_get_task_port",
               3459:"task_dyld_process_info_notify_deregister",4821:"mach_vm_remap_new_external"}
assert all(wire.get(n)==name for n,name in expected_wire.items())
assert re.search(r"task_dyld_process_info_notify_register\(\s*target_task\s*:\s*task_read_t;\s*notify\s*:\s*mach_port_make_send_t",defs)
assert re.search(r"task_dyld_process_info_notify_deregister\(\s*target_task\s*:\s*task_read_t;\s*notify\s*:\s*mach_port_name_t",defs)
assert "ipc_port_translate_receive(current_space(), rcv_name, &sright)" in task
assert "mac_task_check_dyld_process_info_notify_register()" in task
assert "ipc_port_release_send(release_ports[i])" in task
assert "ipc_right_dealloc(current_space(), copyout_names[i], entry)" in trap
assert ipc.count("dyld_notifiers = task->itk_dyld_notify")==2
assert "MACH_TRAP(task_dyld_process_info_notify_get_trap, 2, 4, munge_ll)" in (x/"osfmk/kern/syscall_sw.c").read_text()
assert "In0P->notify.disposition != 17" in server_text
assert "task_start_peeking" not in task+defs+trap
layout_src=out/"layout.c"
layout_src.write_text("""#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
typedef uint32_t user32_addr_t, user32_ulong_t, user32_size_t, mach_port_name_t;
typedef uint64_t user64_addr_t, user64_ulong_t, user64_size_t;
#include DYLD_LAYOUT_HEADER
_Static_assert(DYLD_MAX_PROCESS_INFO_NOTIFY_COUNT == 8, "eight notifier slots");
_Static_assert(DYLD_PROCESS_INFO_NOTIFY_MAGIC == 0x49414E46, "magic ABI");
_Static_assert(offsetof(struct user64_dyld_all_image_infos, notifyMachPorts) == 200, "64-bit notify offset");
_Static_assert(offsetof(struct user32_dyld_all_image_infos, notifyMachPorts) == 116, "32-bit notify offset");
int main(void) {
  printf("{\\"user32_notify_offset\\":%zu,\\"user64_notify_offset\\":%zu,\\"user32_size\\":%zu,\\"user64_size\\":%zu}\\n",
    offsetof(struct user32_dyld_all_image_infos, notifyMachPorts),
    offsetof(struct user64_dyld_all_image_infos, notifyMachPorts),
    sizeof(struct user32_dyld_all_image_infos),sizeof(struct user64_dyld_all_image_infos));
  return 0;
}
""")
layouts={}
commands=[]
for label,header in [("apple",ref/"osfmk/kdp/kdp_dyld.h"),("backport",x/"osfmk/kdp/kdp_dyld.h")]:
    executable=out/("layout-"+label)
    cmd=["/usr/bin/clang","-std=c11","-Wall","-Wextra","-Werror",
         '-DDYLD_LAYOUT_HEADER="'+str(header)+'"',str(layout_src),"-o",str(executable)]
    commands.append(cmd)
    subprocess.run(cmd,check=True,capture_output=True,text=True)
    layouts[label]=json.loads(subprocess.check_output([str(executable)],text=True))
assert layouts["apple"]==layouts["backport"]
kernel=a/"images/arm-launchd-permissions-03/kernel.arm64.macho"
symbols_kernel=a/"images/arm-launchd-permissions-03/kernel.arm64.unstripped"
nm=subprocess.check_output(["/usr/bin/llvm-nm",str(symbols_kernel)],text=True)
required=["__Xtask_dyld_process_info_notify_register","__Xtask_dyld_process_info_notify_deregister",
          "_task_dyld_process_info_notify_register","_task_dyld_process_info_notify_deregister",
          "_task_dyld_process_info_notify_get_trap","_task_dyld_process_info_update_helper"]
symbols=[line for line in nm.splitlines() if line.split()[-1] in required]
assert len(symbols)==len(required)
accepted="b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9"
assert sha(kernel)==accepted
assert snapshot=={rel:sha(x/rel) for rel in paths}
report={"status":"PASS static audit; existing backport retained without kernel changes",
        "reference_tag":"apple-oss-distributions/xnu xnu-7195.141.2",
        "reference_provenance":str(ref/"provenance.json"),
        "kernel_sha256":accepted,"symbols_kernel":str(symbols_kernel),
        "symbols_kernel_sha256":sha(symbols_kernel),"required_symbols":symbols,
        "generated_task_server":str(server),"generated_task_server_sha256":sha(server),
        "preserved_wire_mappings":{n:wire[n] for n in expected_wire},
        "layouts":layouts,"layout_commands":commands,
        "source_sha256":snapshot,
        "manual_findings":[
          "Registration uses task_read conversion and one mach_port_make_send descriptor.",
          "Registration owns the offered send right only on KERN_SUCCESS; ipc_kobject_server destroys the intact request on errors.",
          "Deregistration resolves a receive right in current_space and compares port identity while retaining a temporary port reference.",
          "Eight-slot lazy task storage, dead-right pruning, duplicate/capacity errors, atomic advisory dyld magic and get-trap rollback match Apple.",
          "Init starts with no notifiers; reset and termination detach under itk_lock and release each retained send right outside the lock.",
          "Legacy kalloc plus bzero replaces Apple kalloc_flags Z_ZERO; backport allocates optimistically to inspect the task pointer only under itk_lock.",
          "The format check explicitly rejects unexpected task_info formats; valid 32/64 formats and offsets match Apple.",
          "Caller MAC check uses the existing typed modern-only policy dispatcher; no policy-table broadening or new bypass was added.",
          "task_start_peeking is not a task.defs RPC or kernel handler; its client suspension-stage error is separate from notification registration."
        ],
        "limits":[
          "No new kernel implementation was needed: the accepted b470 artifact already contains the backport.",
          "Dynamic load/unload message content and concurrent exec/reset stress are not established by these focused tests.",
          "MAC-policy denial requires a real policy implementing the modern hook and was not separately injected."
        ]}
(a/"logs/arm-dyld-notify-source-audit-01.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps({k:report[k] for k in ["status","kernel_sha256","preserved_wire_mappings","layouts","required_symbols"]},indent=2))
