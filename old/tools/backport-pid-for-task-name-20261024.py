from pathlib import Path
import hashlib,json,subprocess,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');src=r/'src/ravynos'
files=['Kernel/xnu/bsd/vm/vm_unix.c','Kernel/xnu/osfmk/kern/ipc_tt.c','Kernel/xnu/osfmk/kern/ipc_tt.h','Kernel/xnu/osfmk/vm/vm_protos.h']
before=r/'build/pid-for-task-name-before-20261024';assert not before.exists();before.mkdir()
original={}
for f in files:
 p=src/f;data=p.read_bytes();original[f]=data;out=before/f;out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(data)
p=src/files[0];s=p.read_text();a=s.index('pid_for_task(\n');b=s.index('/*',a)
part=s[a:b];assert part.count('t1 = port_name_to_task_inspect(t);')==1
part=part.replace('t1 = port_name_to_task_inspect(t);','/* PID identity requires NAME capability, not INSPECT. */\n\tt1 = port_name_to_task_name(t);');s=s[:a]+part+s[b:];p.write_text(s)
p=src/files[1];s=p.read_text();a=s.index('task_name_t\nconvert_port_to_task_name(');b=s.index('\n/* Genuine READ input conversion.',a)
old=s[a:b];assert 'ip_kotype(port) == IKOT_TASK_READ' in old
replacement='''static task_name_t
convert_port_to_task_name_locked(ipc_port_t port)
{
    task_name_t task = TASK_NAME_NULL;
    ip_lock_held(port);
    require_ip_active(port);

    if (ip_kotype(port) == IKOT_TASK ||
        ip_kotype(port) == IKOT_TASK_NAME ||
        ip_kotype(port) == IKOT_TASK_READ) {
        task = (task_name_t)ip_get_kobject(port);
        assert(task != TASK_NAME_NULL);
        task_reference_internal(task);
    }
    return task;
}

task_name_t
convert_port_to_task_name(ipc_port_t port)
{
    task_name_t task = TASK_NAME_NULL;
    if (IP_VALID(port)) {
        ip_lock(port);
        if (ip_active(port)) {
            task = convert_port_to_task_name_locked(port);
        }
        ip_unlock(port);
    }
    return task;
}
'''
s=s[:a]+replacement+s[b:]
needle='task_inspect_t\nport_name_to_task_inspect('
assert s.count(needle)==1
addition='''/* Return only an internal NAME-capability reference for PID identity.
 * Translation pins the active kobject until a task reference is acquired.
 * Keep CONTROL/READ/INSPECT conversion rules and exported rights unchanged. */
task_name_t
port_name_to_task_name(mach_port_name_t name)
{
    ipc_port_t port;
    task_name_t task = TASK_NAME_NULL;
    if (MACH_PORT_VALID(name) &&
        ipc_port_translate_send(current_space(), name, &port) == KERN_SUCCESS) {
        task = convert_port_to_task_name_locked(port);
        ip_unlock(port);
    }
    return task;
}

'''
s=s.replace(needle,addition+needle);p.write_text(s)
for f in files[2:]:
 p=src/f;s=p.read_text();needle='extern task_t port_name_to_task_inspect('
 assert s.count(needle)==1;s=s.replace(needle,'extern task_name_t port_name_to_task_name(mach_port_name_t name);\n\n'+needle);p.write_text(s)
parts=[]
for f in files:
 result=subprocess.run(['diff','-u','--label','a/'+f,'--label','b/'+f,str(before/f),str(src/f)],capture_output=True,text=True)
 assert result.returncode==1;parts.append(result.stdout)
patch=''.join(parts)
report={'reason':'Native NAME and READ pid_for_task returns KERN_FAILURE while CONTROL works. Genuine securityd first obtains NAME capability for its audited client, then calls pid_for_task. Monterey uses port_name_to_task_name; Darwin19 source uses inspect converter.','files':{f:{'before_sha256':hashlib.sha256(original[f]).hexdigest(),'after_sha256':hashlib.sha256((src/f).read_bytes()).hexdigest()} for f in files},'patch_sha256':hashlib.sha256(patch.encode()).hexdigest(),'runtime':'UNTESTED'}
for base in (r,w):
 (base/'patches/monterey-pid-for-task-name-20261024.patch').write_text(patch)
 (base/'logs/monterey-pid-for-task-name-source-20261024.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
