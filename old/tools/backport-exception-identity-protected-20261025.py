from pathlib import Path
import difflib,hashlib,json
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');root=r/'src/ravynos/Kernel/xnu';ref=r/'src/apple-xnu-8020.140.41-reference/osfmk';before=r/'build/identity-protected-before-20261025';assert not before.exists();records=[];diffs=[]
def edit(rel,fn):
 p=root/rel;old=p.read_text();new=fn(old);assert new!=old,rel
 b=before/rel;b.parent.mkdir(parents=True,exist_ok=True);b.write_text(old);p.write_text(new)
 records.append({'file':rel,'before':hashlib.sha256(old.encode()).hexdigest(),'after':hashlib.sha256(new.encode()).hexdigest()});diffs.append(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/Kernel/xnu/'+rel,tofile='b/Kernel/xnu/'+rel)))
def types(s):
 needle='#define MACH_EXCEPTION_ERRORS';assert s.count(needle)==1
 return s.replace(needle,'# define EXCEPTION_IDENTITY_PROTECTED       4\n/* Send the thread ID and a task identity token, never live CONTROL ports. */\n\n'+needle)
edit('osfmk/mach/exception_types.h',types)
rpc=(ref/'mach/mach_exc.defs').read_text();a=rpc.index('routine\t\tmach_exception_raise_identity_protected(');b=rpc.index('\n#else\n\tskip;',a);rpc=rpc[a:b]
edit('osfmk/mach/mach_exc.defs',lambda s:s.replace('/* vim: set ft=c : */',rpc+'\n\n/* vim: set ft=c : */'))
def validators(s,n,host=False):
 old='\t\tcase EXCEPTION_STATE_IDENTITY:\n\t\t\tbreak;';assert s.count(old)==n
 s=s.replace(old,'\t\tcase EXCEPTION_STATE_IDENTITY:\n\t\tcase EXCEPTION_IDENTITY_PROTECTED:\n\t\t\tbreak;')
 if host:s=s.replace('switch (new_behavior) {','switch (new_behavior & ~MACH_EXCEPTION_MASK) {')
 needle='\tif (new_flavor != 0 && !VALID_THREAD_STATE_FLAVOR(new_flavor)) {\n\t\treturn KERN_INVALID_ARGUMENT;\n\t}\n';assert s.count(needle)==n
 guard='''
    if ((new_behavior & ~MACH_EXCEPTION_MASK) == EXCEPTION_IDENTITY_PROTECTED) {
        if (!(new_behavior & MACH_EXCEPTION_CODES)) {
            return KERN_INVALID_ARGUMENT;
        }
'''
 if not host:guard+='''        if (IP_VALID(new_port) &&
            (new_port->ip_immovable_receive || new_port->ip_immovable_send)) {
            return KERN_INVALID_RIGHT;
        }
'''
 guard+='    }\n'
 return s.replace(needle,needle+guard)
edit('osfmk/kern/ipc_tt.c',lambda s:validators(s,4))
edit('osfmk/kern/ipc_host.c',lambda s:validators(s,2,True))
def delivery(s):
 s=s.replace('#include <kern/task.h>','#include <kern/task.h>\n#include <kern/task_ident.h>')
 s=s.replace('unsigned long c_thr_exc_raise_state_id = 0;','unsigned long c_thr_exc_raise_state_id = 0;\nunsigned long c_thr_exc_raise_identity_token = 0;')
 needle='\tipc_port_t thread_port = IPC_PORT_NULL, task_port = IPC_PORT_NULL;';assert s.count(needle)==1
 s=s.replace(needle,needle+'\n\tipc_port_t task_token_port = IPC_PORT_NULL;')
 needle='\tif (behavior != EXCEPTION_STATE) {';assert s.count(needle)==1
 s=s.replace(needle,'\tif (behavior != EXCEPTION_STATE && behavior != EXCEPTION_IDENTITY_PROTECTED) {')
 needle='\tswitch (behavior) {';assert s.count(needle)==1
 prep='''    if (behavior == EXCEPTION_IDENTITY_PROTECTED) {
        task_id_token_t token = TASK_ID_TOKEN_NULL;
        /* Keep allocation/lifetime failures honest and try the next handler.
         * The existing token backend explicitly rejects unsupported corpses. */
        kr = task_create_identity_token(task, &token);
        if (kr != KERN_SUCCESS) goto out_release_right;
        task_token_port = convert_task_id_token_to_port(token); /* consumes token */
        if (!IP_VALID(task_token_port)) {
            kr = KERN_RESOURCE_SHORTAGE;
            goto out_release_right;
        }
    }

'''
 s=s.replace(needle,prep+needle)
 needle='\tcase EXCEPTION_STATE_IDENTITY: {';assert s.count(needle)==1
 case='''    case EXCEPTION_IDENTITY_PROTECTED:
        ++c_thr_exc_raise_identity_token;
        if (!code64) {
            kr = KERN_INVALID_ARGUMENT; /* registration rejects this combination */
            goto out_release_right;
        }
        kr = mach_exception_raise_identity_protected(exc_port, thread->thread_id,
            task_token_port, exception, code, codeCnt);
        goto out_release_right;

'''
 s=s.replace(needle,case+needle)
 needle='out_release_right:\n';assert s.count(needle)==1
 return s.replace(needle,needle+'\n\tif (IP_VALID(task_token_port)) ipc_port_release_send(task_token_port);\n')
edit('osfmk/kern/exception.c',delivery)
s=(ref/'kern/ux_handler.c').read_text();a=s.index('kern_return_t\ncatch_mach_exception_raise_identity_protected(');catch=s[a:];assert catch.strip().endswith('}')
edit('osfmk/kern/ux_handler.c',lambda s:s+'\n'+catch)
patch=''.join(diffs)
report={'files':records,'patch_sha256':hashlib.sha256(patch.encode()).hexdigest(),'reference':'Apple xnu-8020.140.41 protected-identity exception behavior4 and mach_exc RPC2408','native_evidence':'AG bounded trace: task_set_exception_ports rejects mask0x2800 behavior0x80000004 flavor7 with KERN_INVALID_ARGUMENT4, causing genuine launchd xpcproxy spawn EINVAL22.','implementation':'Set/swap validation for thread/task/host; require64-bit codes; preserve existing MAC checks; deliver real threadID and native real task identity token through generated exact RPC, with send-right cleanup. No CONTROL port sent. Legacy UX fallback rejects this RPC as original Apple handler does.','limit':'Existing task identity backend truthfully rejects corpse tasks with KERN_NOT_SUPPORTED. Protected live-task delivery must be native-tested; corpse lifetime support remains open. INSPECT flavor remains unsupported.','runtime':'UNTESTED'}
for base in (r,w):
 (base/'patches/monterey-exception-identity-protected-20261025.patch').write_text(patch)
 (base/'logs/monterey-exception-identity-protected-source-20261025.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
